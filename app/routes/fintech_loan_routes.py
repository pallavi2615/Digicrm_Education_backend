# app/api/v1/fintech/loans.py
# Loan applications = the "applicant file". Flow:
#   lead WON → draft loan (docs_pending) → KYC verified + credit check → submit →
#   under_review → sanction → disburse (commission auto-created)   |  reject / reopen anywhere
import os
from math import isfinite
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Body, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy import desc, or_
from sqlalchemy.orm import Session

from app.routes.fintech_common_routes import (
    check_feature_access, check_module_access, get_tenant_lead_or_404,
    get_tenant_loan_or_404, save_upload, scope_loans, stored_path, validate_refs,
)
from app.core.deps import get_current_user
from app.db.database import get_db
from app.models.fintech import (
    Commission, CreditCheck, KYCDocument, Lender, LoanApplication, LoanStage, LoanStageHistory,
)
from app.models.user import User
from app.models.tenant import Tenant
from app.routes.fintech_lender_routes import require_lender_admin
from app.schemas.fintech import (
    BulkStageUpdate, LoanCreate, LoanDisburse, LoanReject, LoanResponse, LoanSanction,
    LoanStageUpdate, LoanSubmit, LoanTransition, LoanUpdate,
)
from app.services.kyc_ocr_service import attach_ocr
from app.models.banxx import PlatformLender, PlatformLenderLink
from app.services import loan_products
from app.services.lender_directory import lender_policy, matching_issue, select_lender
from app.services.fintech_workflow import (
    ALLOWED_TRANSITIONS, assert_transition, calc_emi, create_draft_from_lead, eligibility_blockers, lead_is_won,
    sync_loan_from_lead, tenant_criteria_overrides,
    new_application_number, record_history, resolve_payout_pct, submission_readiness,
    upsert_commission, utc_now,
)

router = APIRouter()

NON_NULLABLE_ON_UPDATE = {
    "loan_type", "loan_amount", "requested_amount", "tenure_months",
    "interest_rate", "applicant_name", "applicant_phone",
}


# ═════════════════════════ internal helpers ═════════════════════════
def _move(db: Session, loan: LoanApplication, to: LoanStage, user: User, remarks: Optional[str] = None):
    frm = loan.stage or LoanStage.DOCS_PENDING
    assert_transition(frm, to)
    loan.stage = to
    loan.stage_updated_at = utc_now()
    record_history(db, loan, frm.value, to.value, user.id, remarks)


def _lender_of(db: Session, loan: LoanApplication) -> Optional[Lender]:
    if not loan.lender_id:
        return None
    return db.query(Lender).filter(Lender.id == loan.lender_id, Lender.tenant_id == loan.tenant_id).first()


def _apply_update(db: Session, user: User, loan: LoanApplication, payload: LoanUpdate) -> None:
    if loan.stage == LoanStage.DISBURSED:
        raise HTTPException(409, "Disbursed loan cannot be edited")
    data = payload.model_dump(exclude_unset=True)
    custom = data.pop("custom_fields", None)
    allows_unpriced_draft = (
        loan.stage == LoanStage.DOCS_PENDING
        and loan_products.normalize_loan_type(data.get("loan_type") or loan.loan_type) == "personal"
        and not data.get("lender_id", loan.lender_id)
    )
    for k in NON_NULLABLE_ON_UPDATE:
        if k == "interest_rate" and allows_unpriced_draft:
            continue
        if k in data and data[k] is None:
            data.pop(k)
    if data.get("lender_id"):
        data["lender_id"] = select_lender(
            db, user.tenant_id, data["lender_id"],
            data.get("loan_type", loan.loan_type), data.get("loan_amount", loan.loan_amount),
            data.get("tenure_months", loan.tenure_months),
        )
    validate_refs(db, user, data)
    for k, v in data.items():
        setattr(loan, k, v)
    if custom is not None:                       # merge (send "" / null to clear a key)
        merged = {**(loan.custom_fields or {}), **custom}
        loan.custom_fields = {k: v for k, v in merged.items() if v not in (None, "")}
    if {"loan_amount", "interest_rate", "tenure_months"} & data.keys() and loan.stage != LoanStage.SANCTIONED:
        loan.emi_amount = calc_emi(loan.loan_amount, loan.interest_rate, loan.tenure_months)
    if {"loan_amount", "lender_id"} & data.keys() and loan.stage != LoanStage.SANCTIONED:
        _set_processing_fee(db, loan)


def _set_processing_fee(db: Session, loan: LoanApplication) -> None:
    """Processing fee = lender's fee % x loan amount (indicative, shown to the applicant)."""
    lender = lender_policy(db, loan.tenant_id, loan.lender_id)
    fee_pct = lender.processing_fee_pct if lender else None
    loan.processing_fee = round(loan.loan_amount * float(fee_pct) / 100, 2) if fee_pct is not None and loan.loan_amount else None


# ── stage actions (shared by dedicated endpoints, /stage and bulk) ──
def _do_submit(db, loan, user, p: LoanSubmit):
    assert_transition(loan.stage, LoanStage.SUBMITTED_TO_BANK)
    r = submission_readiness(db, loan)
    if not r["ready"]:
        raise HTTPException(409, {"message": "Loan is not ready to be submitted", "blockers": r["blockers"]})
    if p.bank_reference_number:
        loan.bank_reference_number = p.bank_reference_number
    if p.bank_contact_person:
        loan.bank_contact_person = p.bank_contact_person
    loan.submitted_at = loan.submitted_at or utc_now()
    _move(db, loan, LoanStage.SUBMITTED_TO_BANK, user, p.remarks)


def _assert_eligible(db, loan):
    blockers = eligibility_blockers(db, loan)
    if blockers:
        raise HTTPException(409, {"message": "Loan eligibility requirements are incomplete or unmet", "blockers": blockers})


def _do_review(db, loan, user, remarks=None, bank_ref=None):
    assert_transition(loan.stage, LoanStage.UNDER_REVIEW)
    _assert_eligible(db, loan)
    if bank_ref:
        loan.bank_reference_number = bank_ref
    _move(db, loan, LoanStage.UNDER_REVIEW, user, remarks)


def _do_sanction(db, loan, user, p: LoanSanction):
    assert_transition(loan.stage, LoanStage.SANCTIONED)
    _assert_eligible(db, loan)
    loan.approved_amount = p.approved_amount
    loan.approved_tenure_months = p.approved_tenure_months or loan.tenure_months
    loan.approved_interest_rate = (
        p.approved_interest_rate if p.approved_interest_rate is not None else loan.interest_rate
    )
    loan.emi_amount = calc_emi(loan.approved_amount, loan.approved_interest_rate, loan.approved_tenure_months)
    if p.sanction_letter_url:
        loan.sanction_letter_url = p.sanction_letter_url
    if p.sanction_conditions:
        loan.sanction_conditions = p.sanction_conditions
    if p.bank_reference_number:
        loan.bank_reference_number = p.bank_reference_number
    lender = _lender_of(db, loan)
    if lender and lender.processing_fee_pct and loan.processing_fee is None:
        loan.processing_fee = round(p.approved_amount * lender.processing_fee_pct / 100, 2)
    loan.sanctioned_at = loan.sanctioned_at or utc_now()
    _move(db, loan, LoanStage.SANCTIONED, user, p.remarks)


def _do_disburse(db, loan, user, p: LoanDisburse):
    assert_transition(loan.stage, LoanStage.DISBURSED)
    _assert_eligible(db, loan)
    if loan.approved_amount and p.disbursed_amount > loan.approved_amount * 1.0001:
        raise HTTPException(400, "disbursed_amount cannot exceed the sanctioned amount")
    loan.disbursed_amount = p.disbursed_amount
    if p.disbursement_bank_reference:
        loan.disbursement_bank_reference = p.disbursement_bank_reference
    if p.disbursement_net_amount is not None:
        loan.disbursement_net_amount = p.disbursement_net_amount
    loan.disbursed_at = p.disbursed_at or loan.disbursed_at or utc_now()
    _move(db, loan, LoanStage.DISBURSED, user, p.remarks)
    upsert_commission(db, loan, _lender_of(db, loan), user.id)      # auto commission


def _do_reject(db, loan, user, reason: str):
    assert_transition(loan.stage, LoanStage.REJECTED)
    loan.rejected_at = utc_now()
    loan.rejection_reason = reason
    _move(db, loan, LoanStage.REJECTED, user, reason)


def _do_back_to_docs(db, loan, user, remarks=None):
    was_rejected = loan.stage == LoanStage.REJECTED
    _move(db, loan, LoanStage.DOCS_PENDING, user, remarks or ("Reopened" if was_rejected else "Sent back for documents"))
    if was_rejected:
        loan.rejected_at = None
        loan.rejection_reason = None


def _apply_stage(db, loan, user, p: LoanStageUpdate):
    s = p.stage
    if s == LoanStage.SUBMITTED_TO_BANK:
        _do_submit(db, loan, user, LoanSubmit(bank_reference_number=p.bank_reference_number, remarks=p.remarks))
    elif s == LoanStage.UNDER_REVIEW:
        _do_review(db, loan, user, p.remarks, p.bank_reference_number)
    elif s == LoanStage.SANCTIONED:
        if not p.approved_amount:
            raise HTTPException(400, "approved_amount is required to sanction")
        _do_sanction(db, loan, user, LoanSanction(
            approved_amount=p.approved_amount, sanction_letter_url=p.sanction_letter_url,
            sanction_conditions=p.sanction_conditions, bank_reference_number=p.bank_reference_number,
            remarks=p.remarks))
    elif s == LoanStage.DISBURSED:
        if not p.disbursed_amount:
            raise HTTPException(400, "disbursed_amount is required to disburse")
        _do_disburse(db, loan, user, LoanDisburse(
            disbursed_amount=p.disbursed_amount, disbursement_bank_reference=p.disbursement_bank_reference,
            disbursement_net_amount=p.disbursement_net_amount, remarks=p.remarks))
    elif s == LoanStage.REJECTED:
        if not (p.rejection_reason or "").strip():
            raise HTTPException(400, "rejection_reason is required")
        _do_reject(db, loan, user, p.rejection_reason)
    else:
        _do_back_to_docs(db, loan, user, p.remarks)


# ═════════════════════════ CRUD ═════════════════════════
@router.get("/loans", response_model=List[LoanResponse])
def list_loans(
    stage: Optional[LoanStage] = Query(None),
    loan_type: Optional[str] = Query(None),
    lender_id: Optional[int] = Query(None),
    agent_id: Optional[int] = Query(None),
    search: Optional[str] = Query(None),
    date_from: Optional[datetime] = Query(None),
    date_to: Optional[datetime] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    check_module_access(db, user, "loans")
    q = scope_loans(db.query(LoanApplication).filter(LoanApplication.tenant_id == user.tenant_id), user)
    if stage:
        q = q.filter(LoanApplication.stage == stage)
    if loan_type:
        q = q.filter(LoanApplication.loan_type == loan_type)
    if lender_id:
        q = q.filter(LoanApplication.lender_id == lender_id)
    if agent_id:
        q = q.filter(LoanApplication.agent_id == agent_id)
    if search:
        like = f"%{search}%"
        q = q.filter(or_(
            LoanApplication.applicant_name.ilike(like), LoanApplication.applicant_phone.ilike(like),
            LoanApplication.application_number.ilike(like), LoanApplication.applicant_email.ilike(like),
            LoanApplication.applicant_pan.ilike(like),
        ))
    if date_from:
        q = q.filter(LoanApplication.created_at >= date_from)
    if date_to:
        q = q.filter(LoanApplication.created_at <= date_to)
    return q.order_by(desc(LoanApplication.created_at)).offset(skip).limit(limit).all()


@router.post("/loans", response_model=LoanResponse, status_code=201)
def create_loan(payload: LoanCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    check_feature_access(db, user, "loans", "create")
    data = payload.model_dump(exclude_none=True)
    if data.get("lender_id"):
        data["lender_id"] = select_lender(db, user.tenant_id, data["lender_id"], data.get("loan_type"),
                                          data.get("loan_amount"), data.get("tenure_months"))
    validate_refs(db, user, data)
    loan = LoanApplication(
        tenant_id=user.tenant_id, application_number=new_application_number(), agent_id=user.id,
        stage=LoanStage.DOCS_PENDING, stage_updated_at=utc_now(),
        emi_amount=calc_emi(data.get("loan_amount"), data.get("interest_rate"), data.get("tenure_months")),
        **data,
    )
    db.add(loan)
    db.flush()
    _set_processing_fee(db, loan)
    record_history(db, loan, None, LoanStage.DOCS_PENDING.value, user.id, "Application created")
    db.commit()
    db.refresh(loan)
    return loan


@router.post("/loans/from-lead/{lead_id}", response_model=LoanResponse, status_code=201)
def create_loan_from_lead(
    lead_id: int,
    payload: Optional[LoanUpdate] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Won lead → applicant file. Pre-fills from lead; any field in body overrides."""
    check_feature_access(db, user, "loans", "create")
    lead = get_tenant_lead_or_404(db, lead_id, user.tenant_id)
    if not lead_is_won(lead):
        raise HTTPException(409, "Lead is not in 'won' status")
    dup = db.query(LoanApplication.id, LoanApplication.application_number).filter(
        LoanApplication.tenant_id == user.tenant_id, LoanApplication.lead_id == lead.id).first()
    if dup:
        raise HTTPException(409, f"Loan {dup.application_number} already exists for this lead (id={dup.id})")
    loan = create_draft_from_lead(db, lead, user.id)
    if payload:
        _apply_update(db, user, loan, payload)
    db.commit()
    db.refresh(loan)
    return loan


@router.post("/loans/{loan_id}/sync-from-lead", response_model=LoanResponse)
def sync_from_lead(loan_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Pull the lead's qualification answers (loan type, DOB, PAN, employment, income ...) into the EMPTY fields of this application."""
    check_feature_access(db, user, "loans", "edit")
    loan = get_tenant_loan_or_404(db, loan_id, user, for_update=True)
    if not loan.lead_id:
        raise HTTPException(400, "This application was not created from a lead")
    lead = get_tenant_lead_or_404(db, loan.lead_id, user.tenant_id)
    sync_loan_from_lead(db, loan, lead)
    if loan.emi_amount is None and loan.loan_amount and loan.interest_rate and loan.tenure_months:
        loan.emi_amount = calc_emi(loan.loan_amount, loan.interest_rate, loan.tenure_months)
    db.commit()
    db.refresh(loan)
    return loan


@router.get("/loans/{loan_id}", response_model=LoanResponse)
def get_loan(loan_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    check_module_access(db, user, "loans")
    return get_tenant_loan_or_404(db, loan_id, user)


@router.api_route("/loans/{loan_id}", methods=["PUT", "PATCH"], response_model=LoanResponse)
def update_loan(loan_id: int, payload: LoanUpdate, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    check_feature_access(db, user, "loans", "edit")
    loan = get_tenant_loan_or_404(db, loan_id, user, for_update=True)
    _apply_update(db, user, loan, payload)
    db.commit()
    db.refresh(loan)
    return loan


@router.delete("/loans/{loan_id}")
def delete_loan(loan_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    check_feature_access(db, user, "loans", "delete")
    loan = get_tenant_loan_or_404(db, loan_id, user, for_update=True)
    if loan.stage in (LoanStage.DISBURSED, LoanStage.SANCTIONED):
        raise HTTPException(400, "Cannot delete a sanctioned/disbursed loan. Reject it instead.")
    db.delete(loan)
    db.commit()
    return {"message": "Loan application deleted"}


# ═════════════════════════ WORKFLOW ACTIONS ═════════════════════════
@router.post("/loans/{loan_id}/submit", response_model=LoanResponse)
def submit_to_bank(loan_id: int, payload: LoanSubmit, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    check_feature_access(db, user, "loans", "submit")
    loan = get_tenant_loan_or_404(db, loan_id, user, for_update=True)
    _do_submit(db, loan, user, payload)
    db.commit(); db.refresh(loan)
    return loan


@router.patch("/loans/{loan_id}/under-review", response_model=LoanResponse)
def mark_under_review(loan_id: int, payload: LoanTransition, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    check_feature_access(db, user, "loans", "update_stage")
    loan = get_tenant_loan_or_404(db, loan_id, user, for_update=True)
    _do_review(db, loan, user, payload.remarks, payload.bank_reference_number)
    db.commit(); db.refresh(loan)
    return loan


@router.patch("/loans/{loan_id}/sanction", response_model=LoanResponse)
def mark_sanctioned(loan_id: int, payload: LoanSanction, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    check_feature_access(db, user, "loans", "sanction")
    loan = get_tenant_loan_or_404(db, loan_id, user, for_update=True)
    _do_sanction(db, loan, user, payload)
    db.commit(); db.refresh(loan)
    return loan


@router.patch("/loans/{loan_id}/disburse", response_model=LoanResponse)
def mark_disbursed(loan_id: int, payload: LoanDisburse, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    check_feature_access(db, user, "loans", "disburse")
    loan = get_tenant_loan_or_404(db, loan_id, user, for_update=True)
    _do_disburse(db, loan, user, payload)
    db.commit(); db.refresh(loan)
    return loan


@router.patch("/loans/{loan_id}/reject", response_model=LoanResponse)
def reject_loan(loan_id: int, payload: LoanReject, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    check_feature_access(db, user, "loans", "reject")
    loan = get_tenant_loan_or_404(db, loan_id, user, for_update=True)
    _do_reject(db, loan, user, payload.reason)
    db.commit(); db.refresh(loan)
    return loan


@router.patch("/loans/{loan_id}/reopen", response_model=LoanResponse)
def reopen_loan(loan_id: int, payload: LoanTransition, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    """rejected → docs_pending, or submitted/under_review → docs_pending (bank raised a query)."""
    check_feature_access(db, user, "loans", "reopen")
    loan = get_tenant_loan_or_404(db, loan_id, user, for_update=True)
    _do_back_to_docs(db, loan, user, payload.remarks)
    db.commit(); db.refresh(loan)
    return loan


@router.patch("/loans/{loan_id}/stage", response_model=LoanResponse)
def update_loan_stage(loan_id: int, payload: LoanStageUpdate, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    """Generic move (kanban drag-drop). Same guards as the dedicated endpoints."""
    check_feature_access(db, user, "loans", "update_stage")
    loan = get_tenant_loan_or_404(db, loan_id, user, for_update=True)
    _apply_stage(db, loan, user, payload)
    db.commit(); db.refresh(loan)
    return loan


@router.post("/loans/bulk-stage-update")
def bulk_update_loan_stage(payload: BulkStageUpdate, db: Session = Depends(get_db),
                           user: User = Depends(get_current_user)):
    check_feature_access(db, user, "loans", "bulk_update")
    if payload.stage in (LoanStage.SANCTIONED, LoanStage.DISBURSED):
        raise HTTPException(400, "Sanction/disburse need per-loan amounts; use the dedicated endpoints")
    loans = scope_loans(db.query(LoanApplication).filter(
        LoanApplication.id.in_(payload.loan_ids), LoanApplication.tenant_id == user.tenant_id), user
    ).order_by(LoanApplication.id).with_for_update().all()

    updated, failed = [], []
    found = {l.id for l in loans}
    failed += [{"loan_id": i, "error": "not found"} for i in payload.loan_ids if i not in found]
    for loan in loans:
        try:
            with db.begin_nested():
                _apply_stage(db, loan, user, LoanStageUpdate(
                    stage=payload.stage, remarks=payload.remarks, rejection_reason=payload.rejection_reason))
            updated.append(loan.id)
        except HTTPException as e:
            failed.append({"loan_id": loan.id, "error": e.detail})
    db.commit()
    return {"stage": payload.stage.value, "updated": updated, "failed": failed}


# ═════════════════════════ SANCTION LETTER (upload / download) ═════════════════════════
@router.post("/loans/{loan_id}/sanction-letter", response_model=LoanResponse)
async def upload_sanction_letter(loan_id: int, file: UploadFile = File(...), db: Session = Depends(get_db),
                                 user: User = Depends(get_current_user)):
    check_feature_access(db, user, "loans", "sanction")
    loan = get_tenant_loan_or_404(db, loan_id, user)
    if loan.stage not in (LoanStage.SUBMITTED_TO_BANK, LoanStage.UNDER_REVIEW,
                          LoanStage.SANCTIONED, LoanStage.DISBURSED):
        raise HTTPException(409, "Sanction letter can be uploaded only after submission to bank")
    unique, _, _ = await save_upload(file, "sanction")
    old = loan.sanction_letter_url
    if old and old.startswith("local:"):
        p = stored_path("sanction", old[6:])
        if os.path.exists(p):
            os.remove(p)
    loan.sanction_letter_url = f"local:{unique}"
    db.commit(); db.refresh(loan)
    return loan


@router.get("/loans/{loan_id}/sanction-letter")
def download_sanction_letter(loan_id: int, db: Session = Depends(get_db),
                             user: User = Depends(get_current_user)):
    check_module_access(db, user, "loans")
    loan = get_tenant_loan_or_404(db, loan_id, user)
    url = loan.sanction_letter_url
    if not url:
        raise HTTPException(404, "No sanction letter")
    if url.startswith("local:"):
        path = stored_path("sanction", url[6:])
        if not os.path.exists(path):
            raise HTTPException(404, "File not found on disk")
        return FileResponse(path, filename=f"sanction_{loan.application_number}{os.path.splitext(path)[1]}")
    if url.startswith(("http://", "https://")):
        return RedirectResponse(url)
    raise HTTPException(404, "Unsupported sanction letter location")


# ═════════════════════════ INSIGHTS ═════════════════════════
@router.get("/loans/{loan_id}/readiness")
def loan_readiness(loan_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    check_module_access(db, user, "loans")
    return submission_readiness(db, get_tenant_loan_or_404(db, loan_id, user))


@router.get("/loans/{loan_id}/history")
def loan_history(loan_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    check_module_access(db, user, "loans")
    loan = get_tenant_loan_or_404(db, loan_id, user)
    rows = db.query(LoanStageHistory).filter(LoanStageHistory.loan_id == loan.id).order_by(LoanStageHistory.id).all()
    return [{"id": r.id, "from_stage": r.from_stage, "to_stage": r.to_stage,
             "changed_by": r.changed_by, "remarks": r.remarks, "created_at": r.created_at} for r in rows]


def _eligible_lenders(db: Session, tenant_id: int, loan_type: Optional[str], amount: Optional[float],
                      tenure: Optional[int], include_excluded: bool = False) -> list:
    """Active lenders for product + ticket size + tenure, best payout first. Each row carries the
    interest range / fee / TAT the agent needs, and `suggested_rate` to pre-fill the form."""
    if not loan_type:
        return []
    key = loan_products.normalize_loan_type(loan_type)
    prod = loan_products.PRODUCTS.get(key) if key else None
    amt = amount or 0
    out = []
    links = db.query(PlatformLenderLink).filter_by(tenant_id=tenant_id).all()
    linked_ids = {link.lender_id for link in links}
    platform_ids = {link.platform_lender_id: link.lender_id for link in links}
    candidates = [(row.id, row) for row in db.query(Lender).filter_by(tenant_id=tenant_id, is_active=True)
                  if row.id not in linked_ids]
    candidates.extend((platform_ids.get(row.id, -row.id), row)
                      for row in db.query(PlatformLender).filter_by(is_active=True))
    for lender_id, l in candidates:
        reason = matching_issue(l, loan_type, amount, tenure)
        if reason and not include_excluded:
            continue
        out.append({
            "id": lender_id, "name": l.name, "short_code": l.short_code, "bank_type": l.bank_type, "logo_url": l.logo_url,
            "eligible": reason is None, "reason": reason,
            "payout_percentage": resolve_payout_pct(l, amt) if isinstance(l, Lender) else float(l.payout_percentage),
            "interest_rate_min": l.interest_rate_min, "interest_rate_max": l.interest_rate_max,
            "suggested_rate": l.interest_rate_min if l.interest_rate_min is not None else (prod["rate"]["min"] if prod else None),
            "processing_fee_pct": l.processing_fee_pct,
            "min_ticket_size": l.min_ticket_size, "max_ticket_size": l.max_ticket_size,
            "min_tenure_months": l.min_tenure_months, "max_tenure_months": l.max_tenure_months,
            "expected_sanction_days": getattr(l, "expected_sanction_days", None),
            "expected_disbursement_days": getattr(l, "expected_disbursement_days", None),
        })
    return sorted(out, key=lambda x: (not x["eligible"], -x["payout_percentage"]))


@router.get("/loans/{loan_id}/eligible-lenders")
def eligible_lenders(loan_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Active lenders matching product, ticket size and tenure – best payout first."""
    check_module_access(db, user, "loans")
    loan = get_tenant_loan_or_404(db, loan_id, user)
    return _eligible_lenders(db, user.tenant_id, loan.loan_type, loan.loan_amount, loan.tenure_months)


# ── Loan products: drive the dynamic application form ──
@router.get("/loan-products")
def list_loan_products(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Every loan type with its form fields, document rules and amount / tenure / rate limits."""
    check_module_access(db, user, "loans")
    return loan_products.all_public_products()


def _criteria_settings(key, overrides):
    product = loan_products.PRODUCTS[key]
    defaults = {
        "min_amount": product["amount"]["min"], "max_amount": product["amount"]["max"],
        "min_tenure": product["tenure"]["min"], "max_tenure": product["tenure"]["max"],
        **{k: v for k, v in product["criteria"].items() if isinstance(v, (int, float))},
    }
    if product["criteria"].get("ltv_slabs"):
        defaults["max_ltv"] = None
    return {"defaults": defaults, "overrides": {k: overrides[k] for k in defaults if k in overrides}}


@router.get("/loan-products/{key}/criteria-settings")
def get_criteria_settings(key: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_lender_admin(user)
    check_module_access(db, user, "loans")
    if key not in loan_products.PRODUCTS:
        raise HTTPException(404, "Unknown loan type")
    return _criteria_settings(key, tenant_criteria_overrides(db, user.tenant_id, key) or {})


@router.put("/loan-products/{key}/criteria-settings")
def update_criteria_settings(key: str, overrides: dict = Body(...),
                             db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_lender_admin(user)
    check_module_access(db, user, "loans")
    if key not in loan_products.PRODUCTS:
        raise HTTPException(404, "Unknown loan type")
    defaults = _criteria_settings(key, {})["defaults"]
    limits = {
        "min_tenure": (1, 360), "max_tenure": (1, 360), "min_cibil": (300, 900),
        "max_foir": (1, 100), "max_ltv": (1, 100), "min_age": (1, 120),
        "max_age": (1, 120), "max_age_at_maturity": (1, 120),
    }
    for name, value in overrides.items():
        lo, hi = limits.get(name, (0, 1e12))
        if (name not in defaults or type(value) not in (float, int) or not lo <= value <= hi
                or not isfinite(value) or (name.endswith("tenure") and int(value) != value)):
            raise HTTPException(422, f"Invalid value for {name.replace('_', ' ')}")
    effective = {**defaults, **overrides}
    for field in ("amount", "tenure", "age"):
        if f"min_{field}" in effective and effective[f"min_{field}"] > effective[f"max_{field}"]:
            raise HTTPException(422, f"Minimum {field} must be at most the maximum")

    tenant = db.query(Tenant).filter_by(id=user.tenant_id).with_for_update().one()
    config = dict(tenant.launch_config or {})
    criteria = dict(config.get("loan_criteria") or {})
    other_rules = {k: v for k, v in (criteria.get(key) or {}).items() if k not in defaults}
    tenant.launch_config = {**config, "loan_criteria": {**criteria, key: {**other_rules, **overrides}}}
    db.commit()
    return _criteria_settings(key, overrides)


@router.get("/loan-products/lenders")
def loan_product_lenders(
    loan_type: str = Query(...), loan_amount: Optional[float] = Query(None), tenure_months: Optional[int] = Query(None),
    include_excluded: bool = Query(False),
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    """Lenders available for a loan type / amount / tenure – used by the form BEFORE the application exists."""
    check_module_access(db, user, "loans")
    return _eligible_lenders(db, user.tenant_id, loan_type, loan_amount, tenure_months, include_excluded)


@router.post("/loan-products/{key}/check")
def check_loan_criteria(key: str, values: dict = Body(default={}),
                        db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Live eligibility check for the values typed so far (age, income, FOIR, LTV, credit score, lender limits ...)."""
    check_module_access(db, user, "loans")
    k = loan_products.normalize_loan_type(key)
    if not k:
        raise HTTPException(404, "Unknown loan type")
    vals = dict(values or {})
    lender = None
    if vals.get("lender_id"):
        lender = lender_policy(db, user.tenant_id, int(vals["lender_id"]))
    rules = loan_products.evaluate_criteria(k, loan_products.getter_for_values(vals), lender=lender,
                                            overrides=tenant_criteria_overrides(db, user.tenant_id, k))
    failed = [r for r in rules if r["ok"] is not True]
    return {"rules": rules, "passed": not failed, "failed": len(failed)}


@router.post("/loan-products/{key}/documents")
def preview_required_documents(key: str, values: dict = Body(default={}),
                               db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Which documents will be required for the values entered so far (employment, amount, property papers ...)."""
    check_module_access(db, user, "loans")
    k = loan_products.normalize_loan_type(key)
    if not k:
        raise HTTPException(404, "Unknown loan type")
    return loan_products.document_groups(k, loan_products.getter_for_values(values or {}), (values or {}).get("employment_type"))


@router.get("/loans/{loan_id}/360")
def get_loan_360(loan_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    check_module_access(db, user, "loans")
    loan = get_tenant_loan_or_404(db, loan_id, user)
    if loan.lead_id and not (loan.custom_fields or {}).get("_lead_synced") and loan.stage == LoanStage.DOCS_PENDING:
        try:                                            # one-time: older applications get the lead's qualification data
            if sync_loan_from_lead(db, loan, get_tenant_lead_or_404(db, loan.lead_id, user.tenant_id)):
                db.commit(); db.refresh(loan)
        except HTTPException:
            db.rollback()
    lender = _lender_of(db, loan)
    docs = db.query(KYCDocument).filter(KYCDocument.loan_id == loan.id).order_by(KYCDocument.id).all()
    attach_ocr(db, user.tenant_id, docs)          # latest OCR / auto-verify summary per document
    commission = db.query(Commission).filter(Commission.loan_id == loan.id).first()
    checks = db.query(CreditCheck).filter(CreditCheck.loan_id == loan.id).order_by(desc(CreditCheck.fetched_at)).all()
    history = db.query(LoanStageHistory).filter(LoanStageHistory.loan_id == loan.id).order_by(LoanStageHistory.id).all()
    ready = submission_readiness(db, loan)
    v = lambda x: getattr(x, "value", x)   # noqa: E731
    since = loan.stage_updated_at or loan.created_at

    return {
        "loan": LoanResponse.model_validate(loan).model_dump(mode="json"),
        "lender": {
            "id": lender.id, "name": lender.name, "short_code": lender.short_code,
            "payout_percentage": lender.payout_percentage, "rm_name": lender.rm_name,
            "rm_phone": lender.rm_phone, "expected_sanction_days": lender.expected_sanction_days,
        } if lender else None,
        "documents": [{
            "id": d.id, "doc_type": v(d.doc_type), "doc_label": d.doc_label, "file_name": d.file_name,
            "download_url": f"/api/v1/fintech/kyc/{d.id}/download", "status": v(d.status),
            "verified_at": d.verified_at, "rejection_reason": d.rejection_reason,
            "ocr": getattr(d, "ocr", None),
        } for d in docs],
        "document_checklist": ready["checklist"],
        "commission": {
            "id": commission.id, "disbursed_amount": commission.disbursed_amount,
            "payout_percentage": commission.payout_percentage, "expected_amount": commission.expected_amount,
            "tds_deducted": commission.tds_deducted, "net_expected": commission.net_expected,
            "received_amount": commission.received_amount, "status": v(commission.status),
            "received_date": commission.received_date,
        } if commission else None,
        "credit_checks": [{
            "id": c.id, "bureau_name": c.bureau_name, "cibil_score": c.cibil_score,
            "score_band": c.score_band, "report_url": c.report_url, "fetched_at": c.fetched_at,
        } for c in checks],
        "timeline": [{"from": h.from_stage, "to": h.to_stage, "by": h.changed_by,
                      "remarks": h.remarks, "at": h.created_at} for h in history],
        "next_stages": sorted(s.value for s in ALLOWED_TRANSITIONS.get(loan.stage or LoanStage.DOCS_PENDING, set())),
        "submission_readiness": {"ready": ready["ready"], "blockers": ready["blockers"], "criteria": ready["criteria"]},
        "summary": {
            "docs_pending": sum(1 for d in docs if v(d.status) == "pending"),
            "docs_verified": sum(1 for d in docs if v(d.status) == "verified"),
            "docs_rejected": sum(1 for d in docs if v(d.status) == "rejected"),
            "days_in_stage": (utc_now() - since).days if since else 0,
        },
    }