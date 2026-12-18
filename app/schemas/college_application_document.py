from datetime import datetime
from typing import Optional, Literal

from pydantic import BaseModel, Field


class CollegeApplicationDocumentVerify(BaseModel):
    status: Literal["approved", "rejected", "reupload_required"]
    remarks: Optional[str] = Field(default=None, max_length=2000)


class CollegeApplicationDocumentOut(BaseModel):
    id: int
    tenant_id: int
    college_application_id: int
    application_id: int
    document_type: str
    document_name: str
    document_url: Optional[str] = None
    file_name: Optional[str] = None
    file_url: Optional[str] = None
    document_number: Optional[str] = None
    status: str
    remarks: Optional[str] = None
    rejection_reason: Optional[str] = None
    uploaded_by: Optional[int] = None
    verified_by: Optional[int] = None
    verified_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class CollegeApplicationDocumentActivityOut(BaseModel):
    id: int
    tenant_id: int
    document_id: int
    action: str
    old_status: Optional[str] = None
    new_status: Optional[str] = None
    remarks: Optional[str] = None
    performed_by: Optional[int] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True
