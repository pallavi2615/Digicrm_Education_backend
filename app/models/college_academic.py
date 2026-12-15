from sqlalchemy import (
    Column, Integer, String, Boolean, Date, DateTime, ForeignKey,
    UniqueConstraint, Index, CheckConstraint
)
from sqlalchemy.sql import func

from app.db.database import Base


class CollegeAcademicSession(Base):
    __tablename__ = "college_academic_sessions"
    __table_args__ = (
        UniqueConstraint(
            "college_id", "session_name",
            name="uq_college_academic_session_name",
        ),
        Index(
            "ix_college_academic_session_tenant_college",
            "tenant_id", "college_id",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(
        Integer, ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    college_id = Column(
        Integer, ForeignKey("colleges.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )

    session_name = Column(String(100), nullable=False, index=True)
    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)

    admission_start_date = Column(Date, nullable=True)
    admission_end_date = Column(Date, nullable=True)
    application_start_date = Column(Date, nullable=True)
    application_end_date = Column(Date, nullable=True)

    is_active = Column(Boolean, nullable=False, default=True, index=True)

    created_by = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
    )
    updated_by = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
    )
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(),
        onupdate=func.now(),
    )


class CollegeIntake(Base):
    __tablename__ = "college_intakes"
    __table_args__ = (
        UniqueConstraint(
            "academic_session_id", "program_id",
            name="uq_college_intake_session_program",
        ),
        Index(
            "ix_college_intake_tenant_college_session",
            "tenant_id", "college_id", "academic_session_id",
        ),
        CheckConstraint("intake_capacity >= 0", name="ck_intake_capacity_nonnegative"),
        CheckConstraint("reserved_seats >= 0", name="ck_intake_reserved_nonnegative"),
        CheckConstraint("filled_seats >= 0", name="ck_intake_filled_nonnegative"),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(
        Integer, ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    college_id = Column(
        Integer, ForeignKey("colleges.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    academic_session_id = Column(
        Integer,
        ForeignKey("college_academic_sessions.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    program_id = Column(
        Integer, ForeignKey("college_programs.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )

    intake_code = Column(String(100), nullable=True)
    intake_capacity = Column(Integer, nullable=False, default=0)
    reserved_seats = Column(Integer, nullable=False, default=0)
    filled_seats = Column(Integer, nullable=False, default=0)

    is_active = Column(Boolean, nullable=False, default=True, index=True)

    created_by = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
    )
    updated_by = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True,
    )
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(),
        onupdate=func.now(),
    )
