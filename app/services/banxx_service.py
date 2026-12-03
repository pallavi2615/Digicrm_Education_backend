import asyncio
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session
from app.db.database import SessionLocal
from app.models.fintech import LoanApplication
from app.models.banxx import BanxxLeadMapping, BanxxLender, BanxxLenderOffer
from app.services.banxx_client import BanxxClient
from app.services.banxx_crypto import protect_sensitive_value


def _offer_values(item: dict, mapping: BanxxLeadMapping, unmatched: bool = False):
    return dict(
        tenant_id=mapping.tenant_id, loan_id=mapping.loan_id, mapping_id=mapping.id,
        provider_lender_id=int(item["lenderId"]), lender_name=str(item.get("lenderName") or "Unknown lender"),
        lender_logo=item.get("lenderLogo"), offer_amount_up_to=item.get("offerAmountUpTo"),
        offer_tenure=item.get("offerTenure"), offer_interest_rate=item.get("offerInterestRate"),
        offer_processing_fees=item.get("offerProcessingFees"), kfs_url=item.get("kfs"),
        disbursed_date=item.get("disbursedDate"), disbursed_amount=item.get("disbursedAmount"),
        rejection_reason=item.get("rejectionReason"), status=item.get("status"),
        updated_at_provider=item.get("updatedAt"), offer_link=item.get("offerLink"),
        is_unmatched=unmatched, raw_payload=item,
    )

async def submit_personal_loan(db: Session, loan: LoanApplication, tenant_id: int, consent: dict):
    existing = db.query(BanxxLeadMapping).filter_by(tenant_id=tenant_id, loan_id=loan.id).first()
    if existing:
        raise HTTPException(409, "This DigiCRM loan already has a Banxx lead. Refresh its offers instead of submitting again.")
    phone = (loan.applicant_phone or "").strip()
    digits = "".join(ch for ch in phone if ch.isdigit())
    if len(digits) != 10:
        raise HTTPException(422, "Applicant phone must contain a valid 10-digit Indian mobile number")
    pan = (loan.applicant_pan or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", pan):
        raise HTTPException(422, "A valid applicant PAN is required for Banxx Personal Loan submission")
    if not loan.applicant_dob:
        raise HTTPException(422, "Applicant date of birth is required")
    name_parts = (loan.applicant_name or "").strip().split(maxsplit=1)
    if not name_parts:
        raise HTTPException(422, "Applicant name is required")
    employment = consent["employment_status"]
    payload = {
        "mobileNumber": protect_sensitive_value(digits),
        "firstName": name_parts[0], "lastName": name_parts[1] if len(name_parts) > 1 else name_parts[0],
        "pan": protect_sensitive_value(pan), "dob": loan.applicant_dob.strftime("%Y-%m-%d"),
        "email": loan.applicant_email, "pincode": consent["pincode"],
        "monthlyIncome": int(loan.monthly_income or 0),
        "consumerConsentDate": consent["consent_date"].strftime("%Y-%m-%d %H:%M:%S"),
        "consumerConsentIp": str(consent["consent_ip"]), "employmentStatus": employment,
        "waitForAllOffers": consent.get("wait_for_all_offers", 0),
    }
    if not payload["email"] or payload["monthlyIncome"] <= 0:
        raise HTTPException(422, "Applicant email and monthly income are required")
    optional_map = {
        "credit_score_class":"creditScoreClass", "gl_intent":"glIntent", "employer_name":"employerName",
        "office_pincode":"officePincode", "business_registration_type":"businessRegistrationType",
        "residence_type":"residenceType", "business_entity_type":"businessEntityType",
        "business_current_turnover":"businessCurrentTurnover", "business_years":"businessYears",
        "business_account":"businessAccount", "utm_id":"utm_id", "utm_campaign":"utm_campaign",
        "utm_source":"utm_source", "utm_medium":"utm_medium", "utm_content":"utm_content",
        "utm_term":"utm_term", "pid":"pid", "sub_id1":"sub_id1", "sub_id2":"sub_id2", "sub_id3":"sub_id3",
    }
    for source, target in optional_map.items():
        if consent.get(source) is not None:
            payload[target] = consent[source]
    # Enforce conditional required fields specified by Banxx v2.22.
    if employment == 1 and (not payload.get("employerName") or not payload.get("officePincode")):
        raise HTTPException(422, "Salaried applicants require employer_name and office_pincode")
    if employment == 2:
        if "businessRegistrationType" not in payload:
            raise HTTPException(422, "Self-employed applicants require business_registration_type")
        if payload["businessRegistrationType"] != 8:
            needed = ["residenceType", "businessEntityType", "businessCurrentTurnover", "businessYears", "businessAccount"]
            if any(payload.get(k) is None for k in needed):
                raise HTTPException(422, "Self-employed applicants with business proof require residence, entity, turnover, years and business account fields")

    client = BanxxClient()
    response = await client.create_personal_loan_lead(payload)
    provider_lead_id = response.get("leadId")
    if not provider_lead_id:
        raise HTTPException(502, "Banxx response did not include leadId")
    mapping = BanxxLeadMapping(tenant_id=tenant_id, loan_id=loan.id, provider_lead_id=provider_lead_id,
                               product_type="personal_loan", status="submitted", provider_metadata={"message": response.get("message")})
    db.add(mapping); db.commit(); db.refresh(mapping)
    # waitForAllOffers=2 means caller should explicitly refresh after the partner's preparation delay.
    if consent.get("wait_for_all_offers", 0) == 1:
        try:
            await sync_personal_loan_offers(db, mapping, client)
        except HTTPException:
            # The application is already linked. Periodic sync can fetch the offers.
            db.rollback()
    return mapping

def _discover_lender(db, lender_id, name, logo, now):
    lender = db.get(BanxxLender, lender_id)
    if not lender:
        try:
            with db.begin_nested():
                db.add(BanxxLender(provider_lender_id=lender_id, name=name, logo_url=logo, last_seen_at=now))
            return
        except IntegrityError:
            lender = db.get(BanxxLender, lender_id)
            if not lender:
                raise
    if name != "Unknown lender":
        lender.name = name
    if logo:
        lender.logo_url = logo
    lender.last_seen_at = now


async def sync_personal_loan_offers(db: Session, mapping: BanxxLeadMapping, client=None):
    try:
        db.query(BanxxLeadMapping.id).filter_by(id=mapping.id).with_for_update(nowait=True).one()
    except OperationalError as exc:
        db.rollback()
        if getattr(exc.orig, "pgcode", None) == "55P03" or getattr(exc.orig, "sqlstate", None) == "55P03":
            raise HTTPException(409, "Offers are already being refreshed. Try again shortly.") from exc
        raise
    client = client or BanxxClient()
    response = await client.get_personal_loan_offers(mapping.provider_lead_id)
    if not any(key in response for key in ("offers", "unmatchedOffers")):
        raise HTTPException(502, "Banxx offer response is incomplete")

    now = datetime.now(timezone.utc)
    previous = {row.provider_lender_id: row for row in db.query(BanxxLenderOffer).filter_by(mapping_id=mapping.id)}
    incoming = {}
    for key, unmatched in (("unmatchedOffers", True), ("offers", False)):
        for item in response.get(key) or []:
            if isinstance(item, dict) and str(item.get("lenderId", "")).isdigit():
                values = _offer_values(item, mapping, unmatched)
                incoming[values["provider_lender_id"]] = values

    for lender_id in sorted(incoming):
        values = incoming[lender_id]
        _discover_lender(db, lender_id, values["lender_name"], values["lender_logo"], now)
        row = previous.pop(lender_id, None)
        if row is None:
            db.add(BanxxLenderOffer(**values, fetched_at=now))
        else:
            for key, value in values.items():
                setattr(row, key, value)
            row.fetched_at = now
    for row in previous.values():
        row.is_unmatched = True

    mapping.last_offers_sync_at = now
    mapping.last_error = None
    db.commit()


def sync_recent_banxx_offers():
    """Poll consented Banxx applications for seven days after submission."""
    if not os.getenv("BANXX_PARTNER_API_KEY", "").strip():
        return
    asyncio.run(_sync_recent_banxx_offers())


async def _sync_recent_banxx_offers():
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        ids = [
            row.id for row in db.query(BanxxLeadMapping.id).filter(
                BanxxLeadMapping.created_at >= now - timedelta(days=7),
                BanxxLeadMapping.created_at <= now - timedelta(seconds=15),
                or_(BanxxLeadMapping.last_offers_sync_at.is_(None),
                    BanxxLeadMapping.last_offers_sync_at <= now - timedelta(minutes=5)),
            ).order_by(BanxxLeadMapping.last_offers_sync_at.asc().nulls_first(),
                       BanxxLeadMapping.id).limit(10)
        ]
    for mapping_id in ids:
        with SessionLocal() as db:
            mapping = db.query(BanxxLeadMapping).filter_by(id=mapping_id).with_for_update(skip_locked=True).first()
            if not mapping:
                continue
            last_sync = mapping.last_offers_sync_at
            if last_sync and last_sync.replace(tzinfo=timezone.utc) > now - timedelta(minutes=5):
                continue
            try:
                await sync_personal_loan_offers(db, mapping)
            except HTTPException as exc:
                if exc.status_code == 409:
                    continue
                mapping.last_offers_sync_at = now
                mapping.last_error = f"Banxx offer synchronization failed (HTTP {exc.status_code})"
                db.commit()
                if exc.status_code == 429:
                    return
            except Exception:
                logging.getLogger(__name__).exception("Banxx offer synchronization failed")
                db.rollback()


async def sync_personal_loan_summary(db: Session, mapping: BanxxLeadMapping, client=None):
    client = client or BanxxClient()
    data = await client.get_personal_loan_summary(mapping.provider_lead_id)
    summary = data.get("summary") or {}
    mapping.offers_total = summary.get("offersTotal")
    mapping.min_mpr = summary.get("minMPR")
    mapping.max_mpr = summary.get("maxMPR")
    mapping.redirection_url = data.get("redirectionUrl")
    mapping.last_summary_sync_at = datetime.now(timezone.utc)
    db.commit(); db.refresh(mapping)
    return mapping
