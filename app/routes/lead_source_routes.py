"""Lead Sources + Affiliates API — replaces Supabase."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import and_, case, desc, func
from typing import List, Optional
import re
from datetime import datetime
from uuid import UUID

from app.db.database import get_db
from app.core.deps import get_current_user
from app.core.permissions import require_feature_permission
from app.core.scoping import scope_leads
from app.core.constants import SUPER_ADMIN_ROLE as SA_CONST
from app.models.user import User
from app.models.lead import Lead
from app.models.tenant import Tenant
from app.models.lead_source import (
    LeadChannel, LeadCampaign, LeadConversion,
    Affiliate, AffiliatePayoutRequest, AffiliateSettings,
)
from app.schemas.lead_source import (
    LeadChannelCreate, LeadChannelResponse,
    LeadCampaignCreate, LeadCampaignResponse,
    LeadConversionResponse,
    AffiliateResponse, AffiliateUpdate,
    AffiliatePayoutResponse, AffiliatePayoutUpdate,
    AffiliateSettingsResponse, AffiliateSettingsUpdate,
    PartnerSummaryResponse,
    PartnerSummaryRow,
    PartnerAffiliateInfo,
    PartnerSummaryTotals,
    PartnerPayoutRequestCreate,
)

router = APIRouter(prefix="/lead-sources", tags=["Lead Sources"])


def _tenant_filter(query, model, user: User):
    if user.role != SA_CONST:
        query = query.filter(model.tenant_id == user.tenant_id)
    return query


def _slugify(s: str) -> str:
    return re.sub(r"^-|-$", "", re.sub(r"[^a-z0-9]+", "-", s.lower().strip()))


# ═══════════════════════════════════════════════════════
# CHANNELS
# ═══════════════════════════════════════════════════════

@router.get("/channels", response_model=List[LeadChannelResponse])
def list_channels(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = _tenant_filter(db.query(LeadChannel), LeadChannel, user)
    return query.order_by(LeadChannel.name).all()


@router.post("/channels", response_model=LeadChannelResponse, status_code=201)
def create_channel(
    payload: LeadChannelCreate,
    user: User = Depends(require_feature_permission("leads", "create")),
    db: Session = Depends(get_db),
):
    if user.role == SA_CONST:
        pass
    elif not user.tenant_id:
        raise HTTPException(400, "User has no tenant")

    channel = LeadChannel(
        tenant_id=user.tenant_id,
        name=payload.name,
        slug=payload.slug or _slugify(payload.name),
        kind=payload.kind,
        default_group_slug=payload.default_group_slug,
        default_pack_slug=payload.default_pack_slug,
        monthly_cost=payload.monthly_cost,
        is_active=payload.is_active,
    )
    db.add(channel)
    db.commit()
    db.refresh(channel)
    return channel


@router.put("/channels/{channel_id}", response_model=LeadChannelResponse)
def update_channel(
    channel_id: UUID,
    payload: LeadChannelCreate,
    user: User = Depends(require_feature_permission("leads", "edit")),
    db: Session = Depends(get_db),
):
    channel = _tenant_filter(db.query(LeadChannel), LeadChannel, user).filter(LeadChannel.id == channel_id).first()
    if not channel:
        raise HTTPException(404, "Channel not found")

    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(channel, k, v)

    db.commit()
    db.refresh(channel)
    return channel


@router.delete("/channels/{channel_id}", status_code=204)
def delete_channel(
    channel_id: UUID,
    user: User = Depends(require_feature_permission("leads", "delete")),
    db: Session = Depends(get_db),
):
    channel = _tenant_filter(db.query(LeadChannel), LeadChannel, user).filter(LeadChannel.id == channel_id).first()
    if not channel:
        raise HTTPException(404, "Channel not found")
    db.delete(channel)
    db.commit()


# ═══════════════════════════════════════════════════════
# CAMPAIGNS
# ═══════════════════════════════════════════════════════

@router.get("/campaigns", response_model=List[LeadCampaignResponse])
def list_campaigns(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = _tenant_filter(db.query(LeadCampaign), LeadCampaign, user)
    return query.order_by(desc(LeadCampaign.created_at)).all()


@router.post("/campaigns", response_model=LeadCampaignResponse, status_code=201)
def create_campaign(
    payload: LeadCampaignCreate,
    user: User = Depends(require_feature_permission("leads", "create")),
    db: Session = Depends(get_db),
):
    if user.role == SA_CONST:
        pass
    elif not user.tenant_id:
        raise HTTPException(400, "User has no tenant")

    campaign = LeadCampaign(
        tenant_id=user.tenant_id,
        name=payload.name,
        code=payload.code or _slugify(payload.name),
        channel_id=payload.channel_id,
        budget=payload.budget,
        is_active=payload.is_active,
    )
    db.add(campaign)
    db.commit()
    db.refresh(campaign)
    return campaign


# ═══════════════════════════════════════════════════════
# CONVERSIONS
# ═══════════════════════════════════════════════════════

@router.get("/performance")
def lead_source_performance(
    user: User = Depends(require_feature_permission("leads", "view")),
    db: Session = Depends(get_db),
):
    """Count current CRM leads once, preferring explicit channel attribution."""
    attribution = _tenant_filter(db.query(
        LeadConversion.lead_id, LeadConversion.tenant_id,
        LeadConversion.channel_id, LeadConversion.revenue,
        func.row_number().over(
            partition_by=(LeadConversion.tenant_id, LeadConversion.lead_id),
            order_by=(LeadConversion.occurred_at.desc().nulls_last(), LeadConversion.id.desc()),
        ).label("rank"),
    ), LeadConversion, user).filter(LeadConversion.lead_id.isnot(None)).subquery()

    source = func.coalesce(func.nullif(func.lower(func.trim(Lead.source)), ""), "unknown")
    channel_id = LeadChannel.id
    source_group = case((channel_id.is_(None), source), else_=None)
    status = func.coalesce(func.lower(Lead.status), "new")
    won_revenue = case((status == "won", attribution.c.revenue), else_=0)
    rows = scope_leads(db.query(Lead), user, db).outerjoin(
        attribution, and_(attribution.c.lead_id == Lead.id, attribution.c.tenant_id == Lead.tenant_id,
                          attribution.c.rank == 1),
    ).outerjoin(
        LeadChannel, and_(channel_id == attribution.c.channel_id, LeadChannel.tenant_id == Lead.tenant_id),
    ).with_entities(
        channel_id.label("channel_id"), source_group.label("source"), Lead.industry_group,
        status.label("status"), func.count(Lead.id).label("leads"),
        func.coalesce(func.sum(won_revenue), 0).label("revenue"),
    ).group_by(channel_id, source_group, Lead.industry_group, status).all()

    return [
        {"channel_id": row.channel_id, "source": row.source, "industry_group": row.industry_group,
         "status": row.status, "leads": row.leads, "revenue": float(row.revenue)}
        for row in rows
    ]


@router.get("/conversions", response_model=List[LeadConversionResponse])
def list_conversions(
    limit: int = Query(2000, ge=1, le=5000),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = _tenant_filter(db.query(LeadConversion), LeadConversion, user)
    return query.order_by(desc(LeadConversion.occurred_at)).limit(limit).all()


# ═══════════════════════════════════════════════════════
# AFFILIATES — STATIC routes first
# ═══════════════════════════════════════════════════════

@router.get("/affiliates", response_model=List[AffiliateResponse])
def list_affiliates(
    user: User = Depends(require_feature_permission("affiliates", "view")),
    db: Session = Depends(get_db),
):
    query = _tenant_filter(db.query(Affiliate), Affiliate, user)
    return query.order_by(desc(Affiliate.created_at)).all()


# ═══════════════════════════════════════════════════════
# AFFILIATE SETTINGS — static (MUST be before /{affiliate_id})
# ═══════════════════════════════════════════════════════

@router.get("/affiliates/settings", response_model=AffiliateSettingsResponse)
def get_affiliate_settings(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    settings = db.query(AffiliateSettings).filter(AffiliateSettings.id == "default").first()
    if not settings:
        return AffiliateSettingsResponse(
            default_commission_pct=20,
            cookie_days=60,
            payout_terms=None,
        )
    return AffiliateSettingsResponse.model_validate(settings)


@router.put("/affiliates/settings", response_model=AffiliateSettingsResponse)
def update_affiliate_settings(
    payload: AffiliateSettingsUpdate,
    user: User = Depends(require_feature_permission("affiliates", "edit")),
    db: Session = Depends(get_db),
):
    settings = db.query(AffiliateSettings).filter(AffiliateSettings.id == "default").first()
    if not settings:
        settings = AffiliateSettings(id="default", tenant_id=user.tenant_id)
        db.add(settings)

    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(settings, k, v)

    db.commit()
    db.refresh(settings)
    return AffiliateSettingsResponse.model_validate(settings)


# ═══════════════════════════════════════════════════════
# AFFILIATE PAYOUTS — static subpath (MUST be before /{affiliate_id})
# ═══════════════════════════════════════════════════════

@router.get("/affiliates/payouts", response_model=List[AffiliatePayoutResponse])
def list_payouts(
    user: User = Depends(require_feature_permission("affiliates", "view")),
    db: Session = Depends(get_db),
):
    query = _tenant_filter(
        db.query(AffiliatePayoutRequest),
        AffiliatePayoutRequest,
        user,
    )
    rows = query.order_by(desc(AffiliatePayoutRequest.created_at)).limit(200).all()

    result = []
    for r in rows:
        d = AffiliatePayoutResponse.model_validate(r).model_dump()
        if r.affiliate_id:
            aff = db.query(Affiliate).filter(Affiliate.id == r.affiliate_id).first()
            if aff:
                d["affiliate_name"] = aff.name
                d["affiliate_email"] = aff.email
        result.append(AffiliatePayoutResponse(**d))
    return result


@router.put("/affiliates/payouts/{payout_id}", response_model=AffiliatePayoutResponse)
def update_payout(
    payout_id: UUID,
    payload: AffiliatePayoutUpdate,
    user: User = Depends(require_feature_permission("affiliates", "edit")),
    db: Session = Depends(get_db),
):
    payout = _tenant_filter(
        db.query(AffiliatePayoutRequest),
        AffiliatePayoutRequest,
        user,
    ).filter(AffiliatePayoutRequest.id == payout_id).first()

    if not payout:
        raise HTTPException(404, "Payout request not found")

    data = payload.model_dump(exclude_unset=True)

    if data.get("status") == "approved":
        data["approved_at"] = datetime.utcnow()
    if data.get("status") == "paid":
        data["paid_at"] = datetime.utcnow()

    data["processed_by"] = user.id
    data["processed_at"] = datetime.utcnow()

    for k, v in data.items():
        setattr(payout, k, v)

    db.commit()
    db.refresh(payout)
    return AffiliatePayoutResponse.model_validate(payout)


# ═══════════════════════════════════════════════════════
# AFFILIATE DYNAMIC — MUST be LAST
# ═══════════════════════════════════════════════════════

@router.put("/affiliates/{affiliate_id}", response_model=AffiliateResponse)
def update_affiliate(
    affiliate_id: UUID,
    payload: AffiliateUpdate,
    user: User = Depends(require_feature_permission("affiliates", "edit")),
    db: Session = Depends(get_db),
):
    affiliate = _tenant_filter(db.query(Affiliate), Affiliate, user).filter(Affiliate.id == affiliate_id).first()
    if not affiliate:
        raise HTTPException(404, "Affiliate not found")

    data = payload.model_dump(exclude_unset=True)

    if data.get("status") == "approved":
        data["approved_at"] = datetime.utcnow()
        if not affiliate.referral_code and not data.get("referral_code"):
            base = re.sub(r"[^A-Z0-9]", "", (affiliate.name or affiliate.email or "REF").upper())[:6]
            data["referral_code"] = f"{base}{datetime.utcnow().strftime('%H%M')}"

    for k, v in data.items():
        setattr(affiliate, k, v)

    db.commit()
    db.refresh(affiliate)
    return affiliate


@router.delete("/affiliates/{affiliate_id}", status_code=204)
def delete_affiliate(
    affiliate_id: UUID,
    user: User = Depends(require_feature_permission("affiliates", "delete")),
    db: Session = Depends(get_db),
):
    affiliate = _tenant_filter(db.query(Affiliate), Affiliate, user).filter(Affiliate.id == affiliate_id).first()
    if not affiliate:
        raise HTTPException(404, "Affiliate not found")
    db.delete(affiliate)
    db.commit()

# ═══════════════════════════════════════════════════════
# PARTNER PORTAL — Summary
# ═══════════════════════════════════════════════════════

@router.get("/partner/summary", response_model=PartnerSummaryResponse)
def get_partner_summary(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return the current user's affiliate summary."""
    empty = PartnerSummaryResponse()

    affiliate = (
        db.query(Affiliate)
        .filter(Affiliate.email == user.email)
        .first()
    )

    if not affiliate:
        return empty

    affiliate_info = PartnerAffiliateInfo(
        id=str(affiliate.id),
        name=affiliate.name or "",
        email=affiliate.email or "",
        status=affiliate.status or "pending",
        referralCode=affiliate.referral_code,
        commissionPct=float(affiliate.commission_pct or 20),
        payoutMethod=None,
    )

    leads = db.query(Lead).filter(Lead.affiliate_id == affiliate.id).all()

    requests = (
        db.query(AffiliatePayoutRequest)
        .filter(AffiliatePayoutRequest.affiliate_id == affiliate.id)
        .all()
    )

    tenants = db.query(Tenant).all()
    tenant_name_map = {str(t.id): (t.name or "Workspace") for t in tenants}

    bucket = {}

    def row_for(tenant_id):
        key = str(tenant_id) if tenant_id else "__none__"
        if key not in bucket:
            bucket[key] = {
                "tenantId": str(tenant_id) if tenant_id else None,
                "tenantName": tenant_name_map.get(key, "Direct / unassigned") if tenant_id else "Direct / unassigned",
                "referrals": 0,
                "wonReferrals": 0,
                "baseAmount": 0.0,
                "earned": 0.0,
                "requested": 0.0,
                "paid": 0.0,
                "payable": 0.0,
            }
        return bucket[key]

    commission_pct = float(affiliate.commission_pct or 20)

    for l in leads:
        row = row_for(l.tenant_id)
        row["referrals"] += 1
        if l.status == "won":
            row["wonReferrals"] += 1
            base = float(l.estimated_value or 0)
            row["baseAmount"] += base
            row["earned"] += base * commission_pct / 100

    for r in requests:
        row = row_for(r.tenant_id)
        amt = float(r.amount or 0)
        if r.status == "paid":
            row["paid"] += amt
        elif r.status in ("requested", "approved"):
            row["requested"] += amt

    for row in bucket.values():
        row["payable"] = max(0, row["earned"] - row["requested"] - row["paid"])

    rows = [PartnerSummaryRow(**r) for r in sorted(bucket.values(), key=lambda x: -x["earned"])]

    totals = PartnerSummaryTotals(
        earned=sum(r.earned for r in rows),
        requested=sum(r.requested for r in rows),
        paid=sum(r.paid for r in rows),
        payable=sum(r.payable for r in rows),
        referrals=sum(r.referrals for r in rows),
    )

    return PartnerSummaryResponse(
        affiliate=affiliate_info,
        rows=rows,
        totals=totals,
    )


# ═══════════════════════════════════════════════════════
# PARTNER PORTAL — Request Payout
# ═══════════════════════════════════════════════════════

@router.post("/partner/request-payout")
def partner_request_payout(
    payload: PartnerPayoutRequestCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Submit a payout request as the current partner."""
    if payload.amount <= 0:
        raise HTTPException(400, "Amount must be greater than zero")

    affiliate = (
        db.query(Affiliate)
        .filter(Affiliate.email == user.email)
        .first()
    )

    if not affiliate:
        raise HTTPException(404, "You are not a partner")

    if affiliate.status != "approved":
        raise HTTPException(403, "Only approved partners can request a payout")

    payout = AffiliatePayoutRequest(
        tenant_id=affiliate.tenant_id,
        affiliate_id=affiliate.id,
        referral_code=affiliate.referral_code,
        amount=payload.amount,
        method=payload.method,
        notes=payload.notes,
        status="requested",
    )
    db.add(payout)
    db.commit()
    db.refresh(payout)

    return {"ok": True, "id": str(payout.id)}
