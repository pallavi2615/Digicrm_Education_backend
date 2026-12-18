"""Extra tables for the Student Management module (on top of student_profiles,
student_management_details, student_applications, student_counselling_sessions)."""
from sqlalchemy import (
    Column, Integer, String, Text, Boolean, Date, DateTime, ForeignKey, Numeric, UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func

from app.db.database import Base


def _tenant():
    return Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)


def _student(unique=False):
    return Column(Integer, ForeignKey("student_profiles.id", ondelete="CASCADE"),
                  nullable=False, index=True, unique=unique)


class SmCounsellingNeed(Base):
    """What the student wants (filled during counselling). One row per student."""
    __tablename__ = "sm_counselling_needs"
    id = Column(Integer, primary_key=True, index=True)
    tenant_id = _tenant()
    student_profile_id = _student(unique=True)
    preferred_courses = Column(JSONB, nullable=False, default=list)  # ["B.Tech CSE", "BCA"]
    min_budget = Column(Numeric(12, 2), nullable=True)
    max_budget = Column(Numeric(12, 2), nullable=True)
    budget_type = Column(String(20), nullable=True)      # annual / total
    preferred_city = Column(String(100), nullable=True)
    preferred_state = Column(String(100), nullable=True)
    study_mode = Column(String(30), nullable=True)       # regular / distance / online
    hostel_required = Column(Boolean, nullable=False, default=False)
    loan_required = Column(Boolean, nullable=False, default=False)
    career_goals = Column(Text, nullable=True)
    additional_requirements = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class SmFollowup(Base):
    __tablename__ = "sm_followups"
    id = Column(Integer, primary_key=True, index=True)
    tenant_id = _tenant()
    student_profile_id = _student()
    session_id = Column(Integer, ForeignKey("student_counselling_sessions.id", ondelete="SET NULL"), nullable=True)
    followup_type = Column(String(20), nullable=False, default="call")  # call / whatsapp / email / meeting
    due_at = Column(DateTime(timezone=True), nullable=False, index=True)
    status = Column(String(20), nullable=False, default="pending")      # pending / done / cancelled
    notes = Column(Text, nullable=True)
    result = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class SmApplicationDocument(Base):
    __tablename__ = "sm_application_documents"
    id = Column(Integer, primary_key=True, index=True)
    tenant_id = _tenant()
    application_id = Column(Integer, ForeignKey("student_applications.id", ondelete="CASCADE"),
                            nullable=False, index=True)
    document_type = Column(String(80), nullable=False)
    file_name = Column(String(255), nullable=True)
    file_url = Column(Text, nullable=True)                              # null until uploaded
    status = Column(String(20), nullable=False, default="PENDING")  # PENDING / UPLOADED / VERIFIED / REJECTED / REUPLOAD_REQUIRED
    rejection_reason = Column(Text, nullable=True)  # College remarks are also returned as remarks to student/agent
    uploaded_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    uploaded_at = Column(DateTime(timezone=True), nullable=True)
    verified_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    verified_at = Column(DateTime(timezone=True), nullable=True)


class SmEnrollment(Base):
    __tablename__ = "sm_enrollments"
    id = Column(Integer, primary_key=True, index=True)
    tenant_id = _tenant()
    student_profile_id = _student(unique=True)
    application_id = Column(Integer, ForeignKey("student_applications.id", ondelete="SET NULL"), nullable=True)
    enrollment_number = Column(String(50), nullable=False)
    course = Column(String(255), nullable=True)
    branch = Column(String(255), nullable=True)
    batch = Column(String(255), nullable=True)
    joining_date = Column(Date, nullable=True)
    enrolled_on = Column(DateTime(timezone=True), server_default=func.now())
    status = Column(String(20), nullable=False, default="active")       # active / completed / dropped
    drop_reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    __table_args__ = (UniqueConstraint("tenant_id", "enrollment_number", name="uq_sm_enrollment_number"),)


class SmFeePayment(Base):
    __tablename__ = "sm_fee_payments"
    id = Column(Integer, primary_key=True, index=True)
    tenant_id = _tenant()
    student_profile_id = _student()
    receipt_number = Column(String(50), nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)
    mode = Column(String(20), nullable=False, default="cash")           # cash / upi / card / bank / cheque
    reference = Column(String(100), nullable=True)
    paid_on = Column(Date, nullable=False, server_default=func.current_date())
    note = Column(Text, nullable=True)
    received_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint("tenant_id", "receipt_number", name="uq_sm_receipt"),)


class SmStageHistory(Base):
    __tablename__ = "sm_stage_history"
    id = Column(Integer, primary_key=True, index=True)
    tenant_id = _tenant()
    student_profile_id = _student()
    old_stage = Column(String(30), nullable=True)
    new_stage = Column(String(30), nullable=False)
    changed_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    remarks = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())