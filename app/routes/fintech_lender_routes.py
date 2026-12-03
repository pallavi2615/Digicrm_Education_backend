# app/api/v1/fintech/lenders.py
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, func, or_
from sqlalchemy.orm import Session

from app.routes.fintech_common_routes import (
    check_module_access, get_tenant_lender_or_404,
)
from app.core.deps import get_current_user
from app.core.constants import ADMIN_ROLE, SUPER_ADMIN_ROLE
from app.models.banxx import PlatformLenderLink
from app.db.database import get_db
from app.models.fintech import Commission, Lender, LoanApplication, LoanStage
from app.models.user import User
from app.schemas.fintech import LenderCreate, LenderResponse, LenderUpdate

router = APIRouter()


def require_lender_admin(user: User):
    if user.role not in {ADMIN_ROLE, SUPER_ADMIN_ROLE}:
        raise HTTPException(403, "Only an administrator can manage manual lenders")


def _manual_lender(db: Session, lender_id: int, user: User):
    require_lender_admin(user)
    lender = get_tenant_lender_or_404(db, lender_id, user.tenant_id)
    if db.query(PlatformLenderLink).filter_by(lender_id=lender_id).first():
        raise HTTPException(403, "Manage this shared lender in the platform directory")
    return lender


def _dup_short_code(db: Session, tenant_id: int, code: str, exclude_id: Optional[int] = None) -> bool:
    q = db.query(Lender.id).filter(Lender.tenant_id == tenant_id, Lender.short_code == code)
    if exclude_id:
        q = q.filter(Lender.id != exclude_id)
    return q.first() is not None


@router.get("/lenders", response_model=List[LenderResponse])
def list_lenders(
    search: Optional[str] = Query(None),
    bank_type: Optional[str] = Query(None),
    product: Optional[str] = Query(None, description="filter by supported product, e.g. home_loan"),
    is_active: Optional[bool] = Query(True),
    include_shared: bool = Query(True),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    check_module_access(db, user, "lenders")
    q = db.query(Lender).filter(Lender.tenant_id == user.tenant_id)
    if is_active is not None:
        q = q.filter(Lender.is_active == is_active)
    if bank_type:
        q = q.filter(Lender.bank_type == bank_type)
    if not include_shared:
        q = q.filter(~Lender.id.in_(db.query(PlatformLenderLink.lender_id)))
    if search:
        like = f"%{search}%"
        q = q.filter(or_(Lender.name.ilike(like), Lender.short_code.ilike(like)))
    rows = q.order_by(Lender.name.asc()).offset(skip).limit(limit).all()
    if product:      # JSON column → filter in Python (works on every DB)
        from app.services.loan_products import normalize_loan_type
        p, pk = product.lower(), normalize_loan_type(product)
        rows = [r for r in rows if p in [str(x).lower() for x in (r.supported_products or [])]
                or (pk and pk in {normalize_loan_type(x) for x in (r.supported_products or [])})]
    return rows


@router.get("/lenders/{lender_id}", response_model=LenderResponse)
def get_lender(lender_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    check_module_access(db, user, "lenders")
    return get_tenant_lender_or_404(db, lender_id, user.tenant_id)


@router.post("/lenders", response_model=LenderResponse, status_code=201)
def create_lender(payload: LenderCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_lender_admin(user)
    if payload.short_code and _dup_short_code(db, user.tenant_id, payload.short_code):
        raise HTTPException(400, f"Lender with short_code '{payload.short_code}' already exists")
    lender = Lender(tenant_id=user.tenant_id, **payload.model_dump(exclude_none=True))
    db.add(lender)
    db.commit()
    db.refresh(lender)
    return lender


@router.api_route("/lenders/{lender_id}", methods=["PUT", "PATCH"], response_model=LenderResponse)
def update_lender(lender_id: int, payload: LenderUpdate, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    """Partial update – send only what changed (e.g. just payout_percentage)."""
    lender = _manual_lender(db, lender_id, user)
    data = payload.model_dump(exclude_unset=True)
    for required in ("name", "payout_percentage"):
        if required in data and data[required] is None:
            data.pop(required)
    code = data.get("short_code")
    if code and code != lender.short_code and _dup_short_code(db, user.tenant_id, code, lender_id):
        raise HTTPException(400, "short_code already used by another lender")
    for k, v in data.items():
        setattr(lender, k, v)
    db.commit()
    db.refresh(lender)
    return lender


@router.patch("/lenders/{lender_id}/toggle-active", response_model=LenderResponse)
def toggle_lender(lender_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    lender = _manual_lender(db, lender_id, user)
    lender.is_active = not lender.is_active
    db.commit()
    db.refresh(lender)
    return lender


@router.delete("/lenders/{lender_id}")
def delete_lender(lender_id: int, hard: bool = Query(False), db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    lender = _manual_lender(db, lender_id, user)
    if hard:
        linked = db.query(LoanApplication).filter(LoanApplication.lender_id == lender_id).count()
        if linked:
            raise HTTPException(400, f"Cannot hard delete: {linked} loan(s) linked")
        db.delete(lender)
        db.commit()
        return {"message": "Lender permanently deleted"}
    lender.is_active = False
    db.commit()
    return {"message": "Lender disabled (soft delete)"}


@router.get("/lenders/{lender_id}/deals")
def lender_deals(
    lender_id: int,
    stage: Optional[LoanStage] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """'View past deals' – deals list + performance stats for one lender."""
    check_module_access(db, user, "lenders")
    lender = get_tenant_lender_or_404(db, lender_id, user.tenant_id)
    base = db.query(LoanApplication).filter(
        LoanApplication.tenant_id == user.tenant_id, LoanApplication.lender_id == lender_id)

    counts = {
        (k.value if hasattr(k, "value") else str(k)): n
        for k, n in db.query(LoanApplication.stage, func.count(LoanApplication.id))
        .filter(LoanApplication.tenant_id == user.tenant_id, LoanApplication.lender_id == lender_id)
        .group_by(LoanApplication.stage).all()
    }
    total = sum(counts.values())
    disbursed_total = db.query(func.coalesce(func.sum(LoanApplication.disbursed_amount), 0)).filter(
        LoanApplication.tenant_id == user.tenant_id, LoanApplication.lender_id == lender_id,
        LoanApplication.stage == LoanStage.DISBURSED).scalar() or 0
    comm = db.query(
        func.coalesce(func.sum(Commission.net_expected), 0),
        func.coalesce(func.sum(Commission.received_amount), 0),
    ).join(LoanApplication, LoanApplication.id == Commission.loan_id).filter(
        Commission.tenant_id == user.tenant_id, LoanApplication.lender_id == lender_id).first()

    tat_rows = base.filter(
        LoanApplication.stage == LoanStage.DISBURSED,
        LoanApplication.submitted_at.isnot(None), LoanApplication.disbursed_at.isnot(None),
    ).order_by(desc(LoanApplication.disbursed_at)).limit(500).all()
    days = [(l.disbursed_at - l.submitted_at).days for l in tat_rows]

    q = base.filter(LoanApplication.stage == stage) if stage else base
    deals = q.order_by(desc(LoanApplication.created_at)).offset(skip).limit(limit).all()

    return {
        "lender": {"id": lender.id, "name": lender.name, "payout_percentage": lender.payout_percentage,
                   "expected_sanction_days": lender.expected_sanction_days,
                   "expected_disbursement_days": lender.expected_disbursement_days},
        "stats": {
            "total_deals": total,
            "stage_counts": counts,
            "disbursed_amount": round(float(disbursed_total), 2),
            "approval_rate_pct": round(
                (counts.get("sanctioned", 0) + counts.get("disbursed", 0)) / total * 100, 2) if total else 0,
            "avg_submit_to_disburse_days": round(sum(days) / len(days), 1) if days else None,
            "commission_net_expected": round(float(comm[0]), 2),
            "commission_received": round(float(comm[1]), 2),
        },
        "deals": [{
            "id": l.id, "application_number": l.application_number, "applicant_name": l.applicant_name,
            "loan_type": l.loan_type, "loan_amount": l.loan_amount, "approved_amount": l.approved_amount,
            "disbursed_amount": l.disbursed_amount, "stage": l.stage.value if l.stage else None,
            "created_at": l.created_at, "disbursed_at": l.disbursed_at,
        } for l in deals],
    }