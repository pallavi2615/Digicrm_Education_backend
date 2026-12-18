from datetime import datetime
from typing import Optional, Literal

from pydantic import BaseModel, Field


class DocumentUpload(BaseModel):
    document_type: str = Field(min_length=1, max_length=80)
    file_url: str = Field(min_length=1)
    file_name: Optional[str] = Field(default=None, max_length=255)


class VerifyIn(BaseModel):
    status: Literal["VERIFIED", "REJECTED", "REUPLOAD_REQUIRED"]
    rejection_reason: Optional[str] = Field(default=None, max_length=2000)


class StudentApplicationDocumentOut(BaseModel):
    id: int
    application_id: int
    document_type: str
    file_name: Optional[str] = None
    file_url: Optional[str] = None
    status: str
    rejection_reason: Optional[str] = None
    remarks: Optional[str] = None
    uploaded_by: Optional[int] = None
    uploaded_at: Optional[datetime] = None
    verified_by: Optional[int] = None
    verified_at: Optional[datetime] = None

    class Config:
        from_attributes = True
