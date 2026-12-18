from sqlalchemy import (
    Column, Integer, String, Boolean, Date, DateTime, ForeignKey, Numeric,
    Text, UniqueConstraint, Index
)
from sqlalchemy.sql import func
from app.db.database import Base


class EducationPartner(Base):
    __tablename__ = "education_partners"
    __table_args__ = (
        UniqueConstraint("tenant_id", "partner_code", name="uq_education_partner_code"),
        Index("ix_education_partner_tenant_status", "tenant_id", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    partner_code = Column(String(50), nullable=False)
    partner_name = Column(String(255), nullable=False, index=True)
    partner_type = Column(String(50), nullable=False, default="agency")  # agency / consultant / institution / individual
    contact_person = Column(String(200), nullable=True)
    email = Column(String(255), nullable=True, index=True)
    phone = Column(String(30), nullable=True)
    alternate_phone = Column(String(30), nullable=True)
    address = Column(Text, nullable=True)
    city = Column(String(100), nullable=True)
    state = Column(String(100), nullable=True)
    country = Column(String(100), nullable=True)
    commission_type = Column(String(30), nullable=False, default="percentage")  # percentage / fixed
    commission_value = Column(Numeric(12, 2), nullable=False, default=0)
    contract_start = Column(Date, nullable=True)
    contract_end = Column(Date, nullable=True)
    status = Column(String(30), nullable=False, default="pending", index=True)  # pending / active / inactive / rejected
    notes = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class EducationAgent(Base):
    __tablename__ = "education_agents"
    __table_args__ = (
        UniqueConstraint("tenant_id", "user_id", name="uq_education_agent_user"),
        UniqueConstraint("tenant_id", "agent_code", name="uq_education_agent_code"),
        Index("ix_education_agent_tenant_status", "tenant_id", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    partner_id = Column(Integer, ForeignKey("education_partners.id", ondelete="SET NULL"), nullable=True, index=True)
    agent_code = Column(String(50), nullable=False)
    agent_type = Column(String(30), nullable=False, default="agent")  # agent / sub_agent
    commission_type = Column(String(30), nullable=False, default="percentage")
    commission_value = Column(Numeric(12, 2), nullable=False, default=0)
    address = Column(Text, nullable=True)
    city = Column(String(100), nullable=True)
    state = Column(String(100), nullable=True)
    status = Column(String(30), nullable=False, default="active", index=True)  # active / inactive / suspended
    notes = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class EducationPartnerCollege(Base):
    __tablename__ = "education_partner_colleges"
    __table_args__ = (UniqueConstraint("tenant_id", "partner_id", "college_id", name="uq_partner_college_link"),)

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    partner_id = Column(Integer, ForeignKey("education_partners.id", ondelete="CASCADE"), nullable=False, index=True)
    college_id = Column(Integer, ForeignKey("colleges.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(20), nullable=False, default="active")
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class EducationAgentCollege(Base):
    __tablename__ = "education_agent_colleges"
    __table_args__ = (UniqueConstraint("tenant_id", "agent_id", "college_id", name="uq_agent_college_link"),)

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_id = Column(Integer, ForeignKey("education_agents.id", ondelete="CASCADE"), nullable=False, index=True)
    college_id = Column(Integer, ForeignKey("colleges.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(20), nullable=False, default="active")
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
