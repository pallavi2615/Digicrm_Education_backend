
from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    Index,
)
from sqlalchemy.sql import func

from app.db.database import Base


class CollegeStudent(Base):
    __tablename__ = "college_students"

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "college_application_id",
            name="uq_college_student_application",
        ),
        UniqueConstraint(
            "tenant_id",
            "enrollment_number",
            name="uq_college_student_enrollment",
        ),
        Index(
            "ix_college_student_tenant_college_status",
            "tenant_id",
            "college_id",
            "student_status",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    college_id = Column(
        Integer,
        ForeignKey("colleges.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    campus_id = Column(
        Integer,
        ForeignKey("campuses.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    college_application_id = Column(
        Integer,
        ForeignKey("college_applications.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    admission_id = Column(
        Integer,
        ForeignKey("college_admissions.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )

    student_profile_id = Column(
        Integer,
        ForeignKey("student_profiles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    program_id = Column(
        Integer,
        ForeignKey("college_programs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    academic_session_id = Column(
        Integer,
        ForeignKey("college_academic_sessions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    enrollment_number = Column(
        String(100),
        nullable=False,
        index=True,
    )

    roll_number = Column(String(100), nullable=True)

    batch_name = Column(String(150), nullable=True)

    section = Column(String(100), nullable=True)

    student_status = Column(
        String(30),
        nullable=False,
        default="active",
        index=True,
    )
    # active / inactive / graduated / alumni / transferred / dropped

    portal_access_enabled = Column(
        Boolean,
        nullable=False,
        default=True,
    )

    internal_notes = Column(Text, nullable=True)

    created_by = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    updated_by = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    status_updated_by = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class CollegeStudentActivity(Base):
    __tablename__ = "college_student_activities"

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    college_student_id = Column(
        Integer,
        ForeignKey("college_students.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    action = Column(String(100), nullable=False)

    old_value = Column(Text, nullable=True)

    new_value = Column(Text, nullable=True)

    remarks = Column(Text, nullable=True)

    performed_by = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
