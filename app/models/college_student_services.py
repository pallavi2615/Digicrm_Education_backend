from sqlalchemy import (
    Column, Integer, String, Text, Boolean, Date, DateTime, ForeignKey,
    Numeric, UniqueConstraint, Index
)
from sqlalchemy.sql import func
from app.db.database import Base


class CollegeBatch(Base):
    __tablename__ = "college_batches"
    __table_args__ = (
        UniqueConstraint("tenant_id", "college_id", "batch_code", name="uq_college_batch_code"),
        Index("ix_college_batch_college_session", "tenant_id", "college_id", "academic_session_id"),
    )
    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    college_id = Column(Integer, ForeignKey("colleges.id", ondelete="CASCADE"), nullable=False, index=True)
    program_id = Column(Integer, ForeignKey("college_programs.id", ondelete="SET NULL"), nullable=True, index=True)
    academic_session_id = Column(Integer, ForeignKey("college_academic_sessions.id", ondelete="SET NULL"), nullable=True, index=True)
    batch_code = Column(String(80), nullable=False)
    batch_name = Column(String(150), nullable=False)
    section = Column(String(100), nullable=True)
    start_date = Column(Date, nullable=True)
    end_date = Column(Date, nullable=True)
    capacity = Column(Integer, nullable=False, default=0)
    is_active = Column(Boolean, nullable=False, default=True, index=True)
    remarks = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class CollegeFeeStructure(Base):
    __tablename__ = "college_fee_structures"
    __table_args__ = (
        UniqueConstraint("tenant_id", "college_id", "fee_code", name="uq_college_fee_code"),
        Index("ix_college_fee_structure_scope", "tenant_id", "college_id", "program_id", "academic_session_id"),
    )
    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    college_id = Column(Integer, ForeignKey("colleges.id", ondelete="CASCADE"), nullable=False, index=True)
    program_id = Column(Integer, ForeignKey("college_programs.id", ondelete="SET NULL"), nullable=True, index=True)
    academic_session_id = Column(Integer, ForeignKey("college_academic_sessions.id", ondelete="SET NULL"), nullable=True, index=True)
    fee_code = Column(String(80), nullable=False)
    fee_name = Column(String(180), nullable=False)
    fee_type = Column(String(50), nullable=False, default="tuition")
    amount = Column(Numeric(12, 2), nullable=False)
    frequency = Column(String(30), nullable=False, default="one_time")
    due_date = Column(Date, nullable=True)
    description = Column(Text, nullable=True)
    is_mandatory = Column(Boolean, nullable=False, default=True)
    is_active = Column(Boolean, nullable=False, default=True, index=True)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class CollegeStudentFee(Base):
    __tablename__ = "college_student_fees"
    __table_args__ = (
        UniqueConstraint("tenant_id", "college_student_id", "fee_structure_id", name="uq_college_student_fee_assignment"),
        Index("ix_college_student_fee_student", "tenant_id", "college_student_id"),
    )
    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    college_id = Column(Integer, ForeignKey("colleges.id", ondelete="CASCADE"), nullable=False, index=True)
    college_student_id = Column(Integer, ForeignKey("college_students.id", ondelete="CASCADE"), nullable=False, index=True)
    fee_structure_id = Column(Integer, ForeignKey("college_fee_structures.id", ondelete="RESTRICT"), nullable=False, index=True)
    amount = Column(Numeric(12, 2), nullable=False)
    discount_amount = Column(Numeric(12, 2), nullable=False, default=0)
    due_date = Column(Date, nullable=True)
    status = Column(String(20), nullable=False, default="pending")  # pending / partial / paid
    remarks = Column(Text, nullable=True)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class CollegeScholarship(Base):
    __tablename__ = "college_scholarships"
    __table_args__ = (
        UniqueConstraint("tenant_id", "college_id", "scholarship_code", name="uq_college_scholarship_code"),
        Index("ix_college_scholarship_scope", "tenant_id", "college_id", "is_active"),
    )
    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    college_id = Column(Integer, ForeignKey("colleges.id", ondelete="CASCADE"), nullable=False, index=True)
    scholarship_code = Column(String(80), nullable=False)
    scholarship_name = Column(String(180), nullable=False)
    scholarship_type = Column(String(20), nullable=False, default="percentage")  # percentage / fixed
    value = Column(Numeric(12, 2), nullable=False)
    max_amount = Column(Numeric(12, 2), nullable=True)
    eligibility_criteria = Column(Text, nullable=True)
    description = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True, index=True)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class CollegeStudentScholarship(Base):
    __tablename__ = "college_student_scholarships"
    __table_args__ = (
        UniqueConstraint("tenant_id", "college_student_id", "scholarship_id", name="uq_college_student_scholarship"),
        Index("ix_college_student_scholarship_status", "tenant_id", "college_student_id", "status"),
    )
    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    college_id = Column(Integer, ForeignKey("colleges.id", ondelete="CASCADE"), nullable=False, index=True)
    college_student_id = Column(Integer, ForeignKey("college_students.id", ondelete="CASCADE"), nullable=False, index=True)
    scholarship_id = Column(Integer, ForeignKey("college_scholarships.id", ondelete="RESTRICT"), nullable=False, index=True)
    requested_amount = Column(Numeric(12, 2), nullable=True)
    approved_amount = Column(Numeric(12, 2), nullable=True)
    status = Column(String(20), nullable=False, default="pending")  # pending / approved / rejected
    application_note = Column(Text, nullable=True)
    decision_note = Column(Text, nullable=True)
    applied_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
