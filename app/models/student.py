
from sqlalchemy import (
    Column,
    Integer,
    String,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Float,
    UniqueConstraint,
    Index,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func

from app.db.database import Base


class StudentProfile(Base):
    __tablename__ = "student_profiles"

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )

    student_number = Column(
        String(100),
        nullable=False,
        unique=True,
        index=True,
    )

    # Personal Information
    date_of_birth = Column(Date, nullable=True)
    gender = Column(String(30), nullable=True)
    nationality = Column(String(100), nullable=True)

    # Contact & Address
    address = Column(String(500), nullable=True)
    city = Column(String(100), nullable=True)
    state = Column(String(100), nullable=True)
    country = Column(String(100), nullable=True)
    postal_code = Column(String(20), nullable=True)

    # Parent / Guardian Details
    guardian_name = Column(String(200), nullable=True)
    guardian_relationship = Column(String(100), nullable=True)
    guardian_phone = Column(String(30), nullable=True)
    guardian_email = Column(String(255), nullable=True)

    emergency_contact_name = Column(String(200), nullable=True)
    emergency_contact_phone = Column(String(30), nullable=True)

    # Academic Information
    last_qualification = Column(String(200), nullable=True)
    previous_institution = Column(String(255), nullable=True)
    passing_year = Column(Integer, nullable=True)
    percentage = Column(String(20), nullable=True)
    interested_course = Column(String(200), nullable=True)

    academic_info = Column(
        JSONB,
        nullable=False,
        default=dict,
    )

    # Student Status
    student_status = Column(
        String(30),
        nullable=False,
        default="active",
        index=True,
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

    __table_args__ = (
        Index(
            "ix_student_profiles_tenant_status",
            "tenant_id",
            "student_status",
        ),
    )
