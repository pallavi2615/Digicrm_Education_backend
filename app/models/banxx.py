"""Banxx integration persistence models."""
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Boolean, Numeric, JSON, Text, UniqueConstraint, Index
from sqlalchemy.sql import func
from app.db.database import Base

class BanxxLeadMapping(Base):
    __tablename__ = "banxx_lead_mappings"
    __table_args__ = (UniqueConstraint("tenant_id", "loan_id", name="uq_banxx_mapping_tenant_loan"), UniqueConstraint("provider_lead_id", name="uq_banxx_provider_lead_id"), Index("ix_banxx_mapping_tenant_lead", "tenant_id", "provider_lead_id"))
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    loan_id = Column(Integer, ForeignKey("loan_applications.id", ondelete="CASCADE"), nullable=False, index=True)
    provider = Column(String(30), nullable=False, default="banxx")
    provider_lead_id = Column(String(120), nullable=False)
    product_type = Column(String(40), nullable=False, default="personal_loan")
    status = Column(String(40), nullable=False, default="submitted")
    redirection_url = Column(Text)
    offers_total = Column(Integer)
    min_mpr = Column(Numeric(8, 3))
    max_mpr = Column(Numeric(8, 3))
    last_offers_sync_at = Column(DateTime(timezone=True))
    last_summary_sync_at = Column(DateTime(timezone=True))
    last_error = Column(Text)
    provider_metadata = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

class BanxxLenderOffer(Base):
    __tablename__ = "banxx_lender_offers"
    __table_args__ = (UniqueConstraint("mapping_id", "provider_lender_id", name="uq_banxx_offer_mapping_lender"), Index("ix_banxx_offer_tenant_loan", "tenant_id", "loan_id"), Index("ix_banxx_offer_status", "tenant_id", "status"))
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    loan_id = Column(Integer, ForeignKey("loan_applications.id", ondelete="CASCADE"), nullable=False, index=True)
    mapping_id = Column(Integer, ForeignKey("banxx_lead_mappings.id", ondelete="CASCADE"), nullable=False, index=True)
    provider_lender_id = Column(Integer, nullable=False)
    lender_name = Column(String(200), nullable=False)
    lender_logo = Column(Text)
    offer_amount_up_to = Column(String(80))
    offer_tenure = Column(String(100))
    offer_interest_rate = Column(String(100))
    offer_processing_fees = Column(String(150))
    kfs_url = Column(Text)
    disbursed_date = Column(String(30))
    disbursed_amount = Column(String(80))
    rejection_reason = Column(Text)
    status = Column(String(100))
    updated_at_provider = Column(String(40))
    offer_link = Column(Text)
    is_unmatched = Column(Boolean, nullable=False, default=False)
    raw_payload = Column(JSON, nullable=False, default=dict)
    fetched_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

class PlatformLender(Base):
    """Global manual lender directory; write access is platform SuperAdmin only."""
    __tablename__ = "platform_lenders"
    __table_args__ = (UniqueConstraint("short_code", name="uq_platform_lender_shortcode"),)
    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)
    short_code = Column(String(20), nullable=False)
    bank_type = Column(String(50), nullable=False, default="Bank")
    logo_url = Column(String(500))
    website = Column(String(255))
    supported_products = Column(JSON, nullable=False, default=list)
    min_ticket_size = Column(Numeric(14, 2))
    max_ticket_size = Column(Numeric(14, 2))
    min_tenure_months = Column(Integer)
    max_tenure_months = Column(Integer)
    interest_rate_min = Column(Numeric(7, 3))
    interest_rate_max = Column(Numeric(7, 3))
    processing_fee_pct = Column(Numeric(7, 3))
    payout_percentage = Column(Numeric(7, 3), nullable=False, default=1)
    payout_cycle = Column(String(20), nullable=False, default="monthly")
    is_active = Column(Boolean, nullable=False, default=True)
    notes = Column(Text)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class BanxxLender(Base):
    """Public lender identity discovered from the partner's offer responses."""
    __tablename__ = "banxx_lenders"

    provider_lender_id = Column(Integer, primary_key=True, autoincrement=False)
    name = Column(String(200), nullable=False)
    logo_url = Column(Text)
    last_seen_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class PlatformLenderLink(Base):
    """Connect a shared lender to the tenant record used by loans and commissions."""
    __tablename__ = "platform_lender_links"

    platform_lender_id = Column(Integer, ForeignKey("platform_lenders.id", ondelete="CASCADE"), primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True)
    lender_id = Column(Integer, ForeignKey("lenders.id", ondelete="CASCADE"), nullable=False, unique=True)
