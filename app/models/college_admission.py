
from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    Date,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    Index,
)
from sqlalchemy.sql import func

from app.db.database import Base


class CollegeAdmission(Base):
    __tablename__ = "college_admissions"

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "college_application_id",
            name="uq_college_admission_application",
        ),
        UniqueConstraint(
            "tenant_id",
            "admission_number",
            name="uq_college_admission_number",
        ),
        Index(
            "ix_college_admission_tenant_status",
            "tenant_id",
            "admission_status",
        ),
        Index(
            "ix_college_admission_college_status",
            "college_id",
            "admission_status",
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

    college_application_id = Column(
        Integer,
        ForeignKey("college_applications.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    admission_number = Column(String(60), nullable=False, index=True)

    admission_status = Column(
        String(30),
        nullable=False,
        default="provisional",
        index=True,
    )
    # provisional / confirmed / cancelled

    joining_date = Column(Date, nullable=True)
    remarks = Column(Text, nullable=True)
    cancellation_reason = Column(Text, nullable=True)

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

    confirmed_by = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    confirmed_at = Column(DateTime(timezone=True), nullable=True)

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


class CollegeAdmissionActivity(Base):
    __tablename__ = "college_admission_activities"

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    admission_id = Column(
        Integer,
        ForeignKey("college_admissions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    action = Column(String(50), nullable=False)
    old_status = Column(String(30), nullable=True)
    new_status = Column(String(30), nullable=True)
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
