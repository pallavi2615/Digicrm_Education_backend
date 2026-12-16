
from sqlalchemy import (
    Column, Integer, String, Text, DateTime, ForeignKey, Index
)
from sqlalchemy.sql import func

from app.db.database import Base


class CollegeApplicationDocument(Base):
    __tablename__ = "college_application_documents"

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer, ForeignKey("tenants.id"),
        nullable=False, index=True
    )
    college_application_id = Column(
        Integer,
        ForeignKey("college_applications.id"),
        nullable=False,
        index=True
    )

    document_type = Column(String(100), nullable=False)
    document_name = Column(String(255), nullable=False)
    document_url = Column(Text, nullable=False)
    document_number = Column(String(100), nullable=True)

    # pending, approved, rejected, reupload_required
    status = Column(
        String(30), nullable=False, default="pending"
    )
    remarks = Column(Text, nullable=True)

    uploaded_by = Column(
        Integer, ForeignKey("users.id"), nullable=True
    )
    verified_by = Column(
        Integer, ForeignKey("users.id"), nullable=True
    )
    verified_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now()
    )

    __table_args__ = (
        Index(
            "ix_college_app_doc_tenant_application",
            "tenant_id",
            "college_application_id"
        ),
    )


class CollegeApplicationDocumentActivity(Base):
    __tablename__ = "college_application_document_activities"

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer, ForeignKey("tenants.id"),
        nullable=False, index=True
    )
    document_id = Column(
        Integer,
        ForeignKey("college_application_documents.id"),
        nullable=False,
        index=True
    )

    action = Column(String(50), nullable=False)
    old_status = Column(String(30), nullable=True)
    new_status = Column(String(30), nullable=True)
    remarks = Column(Text, nullable=True)

    performed_by = Column(
        Integer, ForeignKey("users.id"), nullable=True
    )

    created_at = Column(
        DateTime(timezone=True), server_default=func.now()
    )
