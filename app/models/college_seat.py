
from sqlalchemy import (
    Column,
    Integer,
    String,
    Boolean,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    Index,
    CheckConstraint,
)
from sqlalchemy.sql import func

from app.db.database import Base


class CollegeSeatMatrix(Base):
    __tablename__ = "college_seat_matrices"

    __table_args__ = (
        UniqueConstraint(
            "academic_session_id",
            "program_id",
            "category",
            "quota",
            "gender",
            name="uq_college_seat_matrix_combination",
        ),
        Index(
            "ix_college_seat_tenant_college",
            "tenant_id",
            "college_id",
        ),
        CheckConstraint(
            "total_seats >= 0",
            name="ck_seat_total_nonnegative",
        ),
        CheckConstraint(
            "reserved_seats >= 0",
            name="ck_seat_reserved_nonnegative",
        ),
        CheckConstraint(
            "allocated_seats >= 0",
            name="ck_seat_allocated_nonnegative",
        ),
        CheckConstraint(
            "reserved_seats + allocated_seats <= total_seats",
            name="ck_seat_capacity_limit",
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

    academic_session_id = Column(
        Integer,
        ForeignKey("college_academic_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    program_id = Column(
        Integer,
        ForeignKey("college_programs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    category = Column(
        String(30),
        nullable=False,
        default="General",
    )

    quota = Column(
        String(50),
        nullable=False,
        default="All India",
    )

    gender = Column(
        String(20),
        nullable=False,
        default="Male",
    )

    total_seats = Column(Integer, nullable=False, default=0)

    reserved_seats = Column(Integer, nullable=False, default=0)

    allocated_seats = Column(Integer, nullable=False, default=0)

    is_active = Column(Boolean, nullable=False, default=True, index=True)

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
    )

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )
