"""Banxx Personal Loan endpoints and platform-wide manual lender directory."""
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError, OperationalError
from app.core.deps import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.models.fintech import LoanApplication, Lender
from app.models.banxx import BanxxLeadMapping, BanxxLender, BanxxLenderOffer, PlatformLender, PlatformLenderLink
from app.schemas.banxx import BanxxOfferResponse, BanxxPersonalLoanSubmit, PlatformLenderCreate, PlatformLenderResponse
from app.core.permissions import require_super_admin
from app.services.fintech_workflow import eligibility_blockers
from app.services.loan_products import normalize_loan_type
from app.services.banxx_service import submit_personal_loan, sync_personal_loan_offers, sync_personal_loan_summary
from app.routes.fintech_common_routes import check_module_access, check_feature_access, get_tenant_loan_or_404

# router = APIRouter(tags=["Fintech - Banxx Lenders"])
router = APIRouter(
    prefix="/fintech",
    tags=["Fintech - Banxx Lenders"]
)

def _personal_loan_or_404(db: Session, loan_id: int, user: User):
    loan = get_tenant_loan_or_404(db, loan_id, user)
    if normalize_loan_type(loan.loan_type) != "personal":
        raise HTTPException(422, "Banxx is available for Personal Loans")
    return loan


def _available_offers(db: Session, loan: LoanApplication):
    rows = db.query(BanxxLenderOffer).filter_by(
        tenant_id=loan.tenant_id, loan_id=loan.id, is_unmatched=False,
    ).order_by(BanxxLenderOffer.lender_name).all()
    return [
        BanxxOfferResponse.model_validate(row)
        for row in rows
        if not row.rejection_reason and (row.status or "").strip().lower() not in {"rejected", "expired", "declined"}
    ]


def _mapping_or_404(db: Session, loan_id: int, tenant_id: int):
    mapping = db.query(BanxxLeadMapping).filter_by(loan_id=loan_id, tenant_id=tenant_id).first()
    if not mapping:
        raise HTTPException(404, "No Banxx lead is linked to this loan application")
    return mapping


@router.get("/lenders/unified")
def unified_lender_directory(
    loan_id: Optional[int] = Query(None),
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    """Returns platform manual lenders plus Banxx offers for a selected loan (when supplied)."""
    check_module_access(db, user, "lenders")
    q = db.query(PlatformLender).filter(PlatformLender.is_active.is_(True))
    if search:
        q = q.filter(PlatformLender.name.ilike(f"%{search}%"))
    platform_manual = q.order_by(PlatformLender.name.asc()).all()
    tenant_manual_q = db.query(Lender).filter(
        Lender.tenant_id == user.tenant_id, Lender.is_active.is_(True),
        ~Lender.id.in_(db.query(PlatformLenderLink.lender_id)),
    )
    discovered = db.query(BanxxLender)
    if search:
        tenant_manual_q = tenant_manual_q.filter(Lender.name.ilike(f"%{search}%"))
        discovered = discovered.filter(BanxxLender.name.ilike(f"%{search}%"))
    offers = []
    if loan_id is not None:
        check_module_access(db, user, "loans")
        loan = get_tenant_loan_or_404(db, loan_id, user)
        if normalize_loan_type(loan.loan_type) == "personal":
            offers = _available_offers(db, loan)
    return {"platform_lenders": platform_manual,
            "tenant_lenders": tenant_manual_q.order_by(Lender.name).all(),
            "banxx_lenders": discovered.order_by(BanxxLender.name).all(),
            "banxx_offers": offers}


@router.post("/lenders/platform", response_model=PlatformLenderResponse, status_code=201)
def create_platform_lender(payload: PlatformLenderCreate, db: Session = Depends(get_db), user: User = Depends(require_super_admin)):
    code = payload.short_code.strip().upper()
    if db.query(PlatformLender.id).filter(PlatformLender.short_code == code).first():
        raise HTTPException(409, "A platform lender with this short_code already exists")
    lender = PlatformLender(**payload.model_dump(exclude={"short_code"}), short_code=code, created_by=user.id)
    db.add(lender)
    _save_platform_lender(db, lender)
    return lender


def _save_platform_lender(db: Session, lender: PlatformLender):
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "A platform lender with this short code already exists") from exc
    db.refresh(lender)


@router.put("/lenders/platform/{lender_id}", response_model=PlatformLenderResponse)
def update_platform_lender(lender_id: int, payload: PlatformLenderCreate, db: Session = Depends(get_db),
                           user: User = Depends(require_super_admin)):
    lender = db.query(PlatformLender).filter_by(id=lender_id).with_for_update().first()
    if not lender:
        raise HTTPException(404, "Platform lender not found")
    for key, value in payload.model_dump().items():
        setattr(lender, key, value.upper() if key == "short_code" else value)
    _save_platform_lender(db, lender)
    return lender


@router.get("/lenders/platform")
def list_platform_lenders(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    check_module_access(db, user, "lenders")
    return db.query(PlatformLender).order_by(PlatformLender.name.asc()).all()


@router.patch("/lenders/platform/{lender_id}/toggle-active", response_model=PlatformLenderResponse)
def toggle_platform_lender(lender_id: int, db: Session = Depends(get_db), user: User = Depends(require_super_admin)):
    lender = db.query(PlatformLender).filter_by(id=lender_id).first()
    if not lender:
        raise HTTPException(404, "Platform lender not found")
    lender.is_active = not lender.is_active
    db.commit(); db.refresh(lender)
    return lender


@router.post("/loans/{loan_id}/banxx/personal/submit")
async def submit_loan_to_banxx(loan_id: int, payload: BanxxPersonalLoanSubmit,
    db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    check_module_access(db, user, "loans")
    check_feature_access(db, user, "loans", "submit")
    loan = _personal_loan_or_404(db, loan_id, user)
    try:
        db.refresh(loan, with_for_update={"nowait": True})
    except OperationalError as exc:
        db.rollback()
        if getattr(exc.orig, "pgcode", None) == "55P03" or getattr(exc.orig, "sqlstate", None) == "55P03":
            raise HTTPException(409, "The application is being updated. Try again shortly.") from exc
        raise
    if getattr(loan.stage, "value", loan.stage) not in {"docs_pending", "submitted_to_bank", "under_review"}:
        raise HTTPException(409, "This application stage does not allow Banxx submission")
    blockers = eligibility_blockers(db, loan, include_lender=False, offer_discovery=True)
    if blockers:
        raise HTTPException(409, {"message": "Loan eligibility requirements are incomplete or unmet", "blockers": blockers})
    mapping = await submit_personal_loan(db, loan, user.tenant_id, payload.model_dump())
    return {"mapping_id": mapping.id, "provider_lead_id": mapping.provider_lead_id,
            "message": "Personal loan application submitted to Banxx", "offers": _available_offers(db, loan)}


@router.post("/loans/{loan_id}/banxx/personal/offers/refresh")
async def refresh_banxx_offers(loan_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    check_module_access(db, user, "loans")
    loan = _personal_loan_or_404(db, loan_id, user)
    mapping = _mapping_or_404(db, loan_id, user.tenant_id)
    await sync_personal_loan_offers(db, mapping)
    offers = _available_offers(db, loan)
    return {"mapping_id": mapping.id, "provider_lead_id": mapping.provider_lead_id,
            "offers_count": len(offers), "offers": offers}


@router.post("/loans/{loan_id}/banxx/personal/summary/refresh")
async def refresh_banxx_summary(loan_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    check_module_access(db, user, "loans")
    _personal_loan_or_404(db, loan_id, user)
    mapping = _mapping_or_404(db, loan_id, user.tenant_id)
    summary = await sync_personal_loan_summary(db, mapping)
    return {"provider_lead_id": summary.provider_lead_id, "offers_total": summary.offers_total,
            "min_mpr": summary.min_mpr, "max_mpr": summary.max_mpr,
            "redirection_url": summary.redirection_url}


@router.get("/loans/{loan_id}/banxx/personal/offers")
def list_banxx_offers(loan_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    check_module_access(db, user, "loans")
    loan = _personal_loan_or_404(db, loan_id, user)
    mapping = _mapping_or_404(db, loan_id, user.tenant_id)
    return {"mapping_id": mapping.id, "provider_lead_id": mapping.provider_lead_id,
            "offers": _available_offers(db, loan)}
