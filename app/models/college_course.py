
from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    Boolean,
    ForeignKey,
    Numeric,
    DateTime,
    UniqueConstraint,
    Index,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.sql import func

from app.db.database import Base


class CollegeProgram(Base):
    __tablename__ = "college_programs"

    __table_args__ = (
        UniqueConstraint(
            "college_id",
            "program_code",
            name="uq_college_program_code",
        ),
        Index("ix_college_program_tenant_college", "tenant_id", "college_id"),
        Index("ix_college_program_campus", "campus_id"),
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

    # Basic program information
    program_name = Column(String(255), nullable=False, index=True)
    program_code = Column(String(100), nullable=True)
    program_type = Column(String(50), nullable=False, default="UG")
    category = Column(String(100), nullable=True)
    specialization = Column(JSONB, nullable=True, default=list)

    description = Column(Text, nullable=True)

    # Duration and delivery
    duration_value = Column(Integer, nullable=False, default=4)
    duration_unit = Column(String(30), nullable=False, default="years")
    study_mode = Column(String(50), nullable=False, default="Offline")

    # Eligibility
    eligibility_criteria = Column(Text, nullable=True)
    minimum_percentage = Column(Numeric(5, 2), nullable=True)
    entrance_exam_required = Column(Boolean, nullable=False, default=False)
    entrance_exams = Column(JSONB, nullable=True, default=list)

    # Fees
    total_fee = Column(Numeric(12, 2), nullable=False, default=0)
    currency = Column(String(10), nullable=False, default="INR")
    fee_structure = Column(JSONB, nullable=True, default=dict)

    # Documents and scholarship information
    required_documents = Column(JSONB, nullable=True, default=list)
    scholarship_details = Column(JSONB, nullable=True, default=list)

    # Additional academic information
    syllabus = Column(Text, nullable=True)
    learning_outcomes = Column(JSONB, nullable=True, default=list)

    # Visibility and status
    is_active = Column(Boolean, nullable=False, default=True)
    is_published = Column(Boolean, nullable=False, default=False)
    application_visible = Column(Boolean, nullable=False, default=True)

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
