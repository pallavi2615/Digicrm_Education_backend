from fastapi import HTTPException

from app.models.banxx import PlatformLender, PlatformLenderLink
from app.models.fintech import Lender
from app.services.loan_products import lender_offers


def matching_issue(lender, loan_type, amount, tenure):
    if not lender.is_active:
        return "Lender is inactive"
    if not lender_offers(lender, loan_type):
        return "Lender does not support this loan type"
    for value, lower, upper, label in (
        (amount, lender.min_ticket_size, lender.max_ticket_size, "Loan amount"),
        (tenure, lender.min_tenure_months, lender.max_tenure_months, "Tenure"),
    ):
        if value is not None and ((lower and value < lower) or (upper and value > upper)):
            return f"{label} is outside the lender's limits"
    return None


def lender_policy(db, tenant_id, lender_id):
    if not lender_id:
        return None
    if lender_id < 0:
        return db.get(PlatformLender, -lender_id)
    lender = db.query(Lender).filter_by(tenant_id=tenant_id, id=lender_id).first()
    if lender is None:
        return None
    link = db.query(PlatformLenderLink).filter_by(tenant_id=tenant_id, lender_id=lender_id).first()
    return db.get(PlatformLender, link.platform_lender_id) if link else lender


def select_lender(db, tenant_id, lender_id, loan_type, amount, tenure):
    if lender_id < 0:
        platform = db.query(PlatformLender).filter_by(id=-lender_id).with_for_update().first()
        lender = platform
    else:
        lender = lender_policy(db, tenant_id, lender_id)
    if lender is None:
        raise HTTPException(404, "Lender not found")
    issue = matching_issue(lender, loan_type, amount, tenure)
    if issue:
        raise HTTPException(422, issue)
    if lender_id > 0:
        return lender_id

    link = db.get(PlatformLenderLink, (platform.id, tenant_id))
    if link:
        return link.lender_id
    fields = (
        "name", "bank_type", "logo_url", "website", "supported_products", "min_ticket_size",
        "max_ticket_size", "min_tenure_months", "max_tenure_months", "interest_rate_min",
        "interest_rate_max", "processing_fee_pct", "payout_percentage", "payout_cycle",
    )
    row = Lender(tenant_id=tenant_id, **{field: getattr(platform, field) for field in fields})
    db.add(row)
    db.flush()
    db.add(PlatformLenderLink(platform_lender_id=platform.id, tenant_id=tenant_id, lender_id=row.id))
    return row.id
