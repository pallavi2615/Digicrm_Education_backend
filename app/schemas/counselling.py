from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field


class CollegeCounsellorCreate(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=200)
    email: EmailStr
    phone: Optional[str] = Field(None, max_length=30)
    password: str = Field(..., min_length=8, max_length=128)


class CounsellorOut(BaseModel):
    user_id: int
    full_name: str
    email: str
    phone: Optional[str] = None
    college_id: int
    college_name: str
    status: str


class CounsellorMeetingCreate(BaseModel):
    student_profile_id: int = Field(gt=0)
    counsellor_user_id: int = Field(gt=0)
    scheduled_at: datetime
    mode: str = Field(default="In person", max_length=30)
    notes: Optional[str] = None


class CounsellingMeetingUpdate(BaseModel):
    status: Optional[str] = Field(None, max_length=30)
    outcome: Optional[str] = None
    notes: Optional[str] = None
    scheduled_at: Optional[datetime] = None
    mode: Optional[str] = Field(None, max_length=30)


class CounsellingMeetingOut(BaseModel):
    id: int
    student_profile_id: Optional[int] = None
    student_name: str
    phone: str
    course: Optional[str] = None
    counsellor: Optional[str] = None
    counsellor_user_id: Optional[int] = None
    scheduled_at: datetime
    mode: str
    status: str
    outcome: Optional[str] = None
    notes: Optional[str] = None
    created_by: Optional[int] = None

    model_config = ConfigDict(from_attributes=True)


class CounsellingDocumentOut(BaseModel):
    id: int
    application_id: int
    document_type: str
    file_name: Optional[str] = None
    file_url: Optional[str] = None
    status: str
    rejection_reason: Optional[str] = None
    uploaded_at: Optional[datetime] = None
    verified_at: Optional[datetime] = None
