
from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class CollegeAdmissionCreate(BaseModel):
    college_application_id: int = Field(gt=0)
    joining_date: Optional[date] = None
    remarks: Optional[str] = Field(default=None, max_length=5000)


class CollegeAdmissionUpdate(BaseModel):
    joining_date: Optional[date] = None
    remarks: Optional[str] = Field(default=None, max_length=5000)


class CollegeAdmissionStatusUpdate(BaseModel):
    admission_status: Literal["confirmed", "cancelled"]
    remarks: Optional[str] = Field(default=None, max_length=5000)


class CollegeAdmissionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    college_id: int
    college_application_id: int
    admission_number: str
    admission_status: str

    joining_date: Optional[date] = None
    remarks: Optional[str] = None
    cancellation_reason: Optional[str] = None

    created_by: Optional[int] = None
    updated_by: Optional[int] = None
    confirmed_by: Optional[int] = None
    confirmed_at: Optional[datetime] = None

    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class CollegeAdmissionActivityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    admission_id: int
    action: str

    old_status: Optional[str] = None
    new_status: Optional[str] = None
    remarks: Optional[str] = None

    performed_by: Optional[int] = None
    created_at: Optional[datetime] = None
