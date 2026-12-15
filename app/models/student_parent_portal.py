from sqlalchemy import Column, Integer, String, Text, Boolean, Date, DateTime, ForeignKey, Numeric, UniqueConstraint, Index
from sqlalchemy.sql import func
from app.db.database import Base


class ParentStudentLink(Base):
    __tablename__ = "parent_student_links"
    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    parent_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    student_profile_id = Column(Integer, ForeignKey("student_profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    relationship = Column(String(50), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (UniqueConstraint("tenant_id", "parent_user_id", "student_profile_id", name="uq_parent_student_link"),)


class StudentPortalAttendance(Base):
    __tablename__ = "student_portal_attendance"
    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    student_profile_id = Column(Integer, ForeignKey("student_profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    attendance_date = Column(Date, nullable=False, index=True)
    status = Column(String(20), nullable=False)  # present / absent / late / leave
    subject = Column(String(255), nullable=True)
    remarks = Column(Text, nullable=True)
    marked_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint("tenant_id", "student_profile_id", "attendance_date", "subject", name="uq_student_attendance_day_subject"),)


class StudentPortalResult(Base):
    __tablename__ = "student_portal_results"
    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    student_profile_id = Column(Integer, ForeignKey("student_profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    exam_name = Column(String(255), nullable=False)
    subject = Column(String(255), nullable=True)
    academic_year = Column(String(30), nullable=True)
    semester = Column(String(50), nullable=True)
    marks_obtained = Column(Numeric(10, 2), nullable=True)
    maximum_marks = Column(Numeric(10, 2), nullable=True)
    grade = Column(String(20), nullable=True)
    result_status = Column(String(30), nullable=False, default="published")
    published_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class StudentPortalCertificate(Base):
    __tablename__ = "student_portal_certificates"
    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    student_profile_id = Column(Integer, ForeignKey("student_profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    certificate_name = Column(String(255), nullable=False)
    certificate_number = Column(String(100), nullable=True, unique=True)
    file_name = Column(String(255), nullable=True)
    file_url = Column(Text, nullable=False)
    issued_on = Column(Date, nullable=True)
    is_published = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
