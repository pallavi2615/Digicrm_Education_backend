from datetime import date, datetime
from decimal import Decimal
from typing import Optional, List
from pydantic import BaseModel, Field, ConfigDict


class ParentStudentLinkCreate(BaseModel):
    parent_user_id: int = Field(..., gt=0)
    student_profile_id: int = Field(..., gt=0)
    relationship: Optional[str] = Field(None, max_length=50)


class ParentStudentLinkResponse(BaseModel):
    id: int
    parent_user_id: int
    student_profile_id: int
    relationship: Optional[str] = None
    is_active: bool
    model_config = ConfigDict(from_attributes=True)


class AttendanceCreate(BaseModel):
    attendance_date: date
    status: str = Field(..., pattern="^(present|absent|late|leave)$")
    subject: Optional[str] = None
    remarks: Optional[str] = None


class ResultCreate(BaseModel):
    exam_name: str = Field(..., min_length=1, max_length=255)
    subject: Optional[str] = None
    academic_year: Optional[str] = None
    semester: Optional[str] = None
    marks_obtained: Optional[Decimal] = Field(None, ge=0)
    maximum_marks: Optional[Decimal] = Field(None, gt=0)
    grade: Optional[str] = None
    result_status: str = Field("published", pattern="^(draft|published)$")
    published_at: Optional[datetime] = None


class CertificateCreate(BaseModel):
    certificate_name: str = Field(..., min_length=1, max_length=255)
    certificate_number: Optional[str] = None
    file_name: Optional[str] = None
    file_url: str = Field(..., min_length=1)
    issued_on: Optional[date] = None
    is_published: bool = True


class PortalTicketCreate(BaseModel):
    subject: str = Field(..., min_length=3, max_length=500)
    description: str = Field(..., min_length=5)
    category: Optional[str] = "student_support"
    priority: str = Field("medium", pattern="^(low|medium|high|urgent)$")


class PortalTicketMessageCreate(BaseModel):
    message: str = Field(..., min_length=1)
