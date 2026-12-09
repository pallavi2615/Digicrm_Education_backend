
from sqlalchemy import (
    Column, Integer, String, ForeignKey, DateTime, Float,
    Text, UniqueConstraint
)
from sqlalchemy.sql import func

from app.db.database import Base


class StudentManagementDetail(Base):
    __tablename__ = "student_management_details"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False, index=True)
    student_profile_id = Column(
        Integer,
        ForeignKey("student_profiles.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True
    )

    course = Column(String(255), nullable=True)
    batch = Column(String(255), nullable=True)
    branch = Column(String(255), nullable=True)
    counsellor = Column(String(255), nullable=True)
    source = Column(String(100), nullable=True)

    stage = Column(String(50), nullable=False, default="lead")
    fee_total = Column(Float, nullable=False, default=0)
    fee_paid = Column(Float, nullable=False, default=0)
    attendance = Column(Float, nullable=True)
    last_score = Column(Float, nullable=True)
    notes = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now()
    )


class StudentApplication(Base):
    __tablename__ = "student_applications"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False, index=True)
    student_profile_id = Column(
        Integer,
        ForeignKey("student_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    application_number = Column(String(100), nullable=False, unique=True, index=True)
    course = Column(String(255), nullable=True)
    branch = Column(String(255), nullable=True)

    status = Column(String(50), nullable=False, default="submitted")
    docs_uploaded = Column(Integer, nullable=False, default=0)
    docs_total = Column(Integer, nullable=False, default=0)
    score_pct = Column(Float, nullable=True)
    scholarship = Column(String(255), nullable=True)
    counsellor = Column(String(255), nullable=True)
    applied_on = Column(DateTime(timezone=True), server_default=func.now())
    rejection_reason = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now()
    )


class StudentCounsellingSession(Base):
    __tablename__ = "student_counselling_sessions"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False, index=True)

    student_profile_id = Column(
        Integer,
        ForeignKey("student_profiles.id", ondelete="SET NULL"),
        nullable=True,
        index=True
    )

    student_name = Column(String(255), nullable=False)
    phone = Column(String(30), nullable=False)
    course = Column(String(255), nullable=True)
    counsellor = Column(String(255), nullable=True)

    scheduled_at = Column(DateTime(timezone=True), nullable=False)
    mode = Column(String(30), nullable=False, default="In person")
    status = Column(String(30), nullable=False, default="scheduled")
    outcome = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)

    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now()
    )


class StudentFeeReminder(Base):
    __tablename__ = "student_fee_reminders"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False, index=True)
    student_profile_id = Column(
        Integer,
        ForeignKey("student_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    requested_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    status = Column(String(30), nullable=False, default="queued")
    message = Column(Text, nullable=True)
    requested_at = Column(DateTime(timezone=True), server_default=func.now())
