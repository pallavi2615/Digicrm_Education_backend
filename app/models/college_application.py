
from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    Index,
)
from sqlalchemy.sql import func

from app.db.database import Base


class CollegeApplication(Base):
    __tablename__ = "college_applications"

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "college_id",
            "application_id",
            name="uq_college_application_mapping",
        ),
        Index(
            "ix_college_application_queue",
            "tenant_id",
            "college_id",
            "review_status",
        ),
        Index(
            "ix_college_application_program",
            "college_id",
            "program_id",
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

    application_id = Column(
        Integer,
        ForeignKey("student_applications.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    program_id = Column(
        Integer,
        ForeignKey("college_programs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    campus_id = Column(
        Integer,
        ForeignKey("campuses.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    academic_session_id = Column(
        Integer,
        ForeignKey("college_academic_sessions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    source = Column(
        String(30),
        nullable=False,
        default="direct",
    )  # direct / agent

    review_status = Column(
        String(40),
        nullable=False,
        default="submitted",
        index=True,
    )
    # submitted / assigned / under_review /
    # information_requested / approved / rejected / withdrawn

    priority = Column(
        String(20),
        nullable=False,
        default="normal",
    )  # low / normal / high / urgent

    assigned_to = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    assigned_by = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    assigned_at = Column(DateTime(timezone=True), nullable=True)

    remarks = Column(Text, nullable=True)
    rejection_reason = Column(Text, nullable=True)
    information_requested = Column(Text, nullable=True)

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


class CollegeApplicationActivity(Base):
    __tablename__ = "college_application_activities"

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    college_application_id = Column(
        Integer,
        ForeignKey("college_applications.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    action = Column(String(50), nullable=False)
    old_status = Column(String(40), nullable=True)
    new_status = Column(String(40), nullable=True)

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
