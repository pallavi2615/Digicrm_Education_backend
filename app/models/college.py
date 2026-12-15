
from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    Boolean,
    DateTime,
    ForeignKey,
    JSON,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from app.db.database import Base


class College(Base):
    __tablename__ = "colleges"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "institution_name",
            name="uq_college_tenant_institution_name",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    institution_name = Column(String(255), nullable=False, index=True)
    college_code = Column(String(100), nullable=True, index=True)

    logo_url = Column(String(500), nullable=True)
    cover_image_url = Column(String(500), nullable=True)
    description = Column(Text, nullable=True)

    email = Column(String(255), nullable=True)
    phone = Column(String(30), nullable=True)
    alternate_phone = Column(String(30), nullable=True)
    website = Column(String(500), nullable=True)
    contact_person = Column(String(255), nullable=True)

    address = Column(Text, nullable=True)
    city = Column(String(100), nullable=True)
    state = Column(String(100), nullable=True)
    country = Column(String(100), nullable=True)
    postal_code = Column(String(20), nullable=True)

    affiliation = Column(JSON, nullable=True, default=list)
    accreditation = Column(JSON, nullable=True, default=list)
    approvals = Column(JSON, nullable=True, default=list)
    recognition = Column(JSON, nullable=True, default=list)

    facilities = Column(JSON, nullable=True, default=list)
    hostel_details = Column(JSON, nullable=True, default=dict)
    placement_details = Column(JSON, nullable=True, default=dict)

    brochure_url = Column(String(500), nullable=True)
    admission_guidelines = Column(Text, nullable=True)

    is_active = Column(Boolean, nullable=False, default=True)
    publication_status = Column(
        String(30),
        nullable=False,
        default="draft",
        index=True,
    )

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

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class CollegeUser(Base):
    __tablename__ = "college_users"
    __table_args__ = (
        UniqueConstraint(
            "college_id",
            "user_id",
            name="uq_college_user",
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

    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    assigned_by = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    created_at = Column(DateTime(timezone=True), server_default=func.now())



class Campus(Base):
    __tablename__ = "campuses"
    __table_args__ = (
        UniqueConstraint(
            "college_id",
            "campus_name",
            name="uq_campus_college_name",
        ),
        UniqueConstraint(
            "college_id",
            "campus_code",
            name="uq_campus_college_code",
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

    campus_name = Column(String(255), nullable=False, index=True)
    campus_code = Column(String(100), nullable=True, index=True)

    campus_type = Column(String(50), nullable=True)
    description = Column(Text, nullable=True)

    email = Column(String(255), nullable=True)
    phone = Column(String(30), nullable=True)
    contact_person = Column(String(255), nullable=True)

    address = Column(Text, nullable=True)
    city = Column(String(100), nullable=True)
    state = Column(String(100), nullable=True)
    country = Column(String(100), nullable=True)
    postal_code = Column(String(20), nullable=True)

    facilities = Column(JSON, nullable=True, default=list)
    infrastructure_details = Column(JSON, nullable=True, default=dict)

    is_active = Column(Boolean, nullable=False, default=True)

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

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )
