
from typing import Optional, Literal
from datetime import datetime

from pydantic import BaseModel, Field, ConfigDict


class CollegeApplicationCreate(BaseModel):
    college_id: int = Field(gt=0)
    application_id: int = Field(gt=0)
    program_id: Optional[int] = Field(default=None, gt=0)
    campus_id: Optional[int] = Field(default=None, gt=0)
    academic_session_id: Optional[int] = Field(default=None, gt=0)

    source: Literal["direct", "agent"] = "direct"
    priority: Literal["low", "normal", "high", "urgent"] = "normal"


class CollegeApplicationAssign(BaseModel):
    assigned_to: int = Field(gt=0)
    remarks: Optional[str] = None


class CollegeApplicationReview(BaseModel):
    review_status: Literal[
        "under_review",
        "information_requested",
        "approved",
        "rejected",
        "withdrawn",
    ]
    remarks: Optional[str] = None
    rejection_reason: Optional[str] = None
    information_requested: Optional[str] = None


class CollegeApplicationPriorityUpdate(BaseModel):
    priority: Literal["low", "normal", "high", "urgent"]


class CollegeApplicationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    college_id: int
    application_id: int
    program_id: Optional[int] = None
    campus_id: Optional[int] = None
    academic_session_id: Optional[int] = None

    source: str
    review_status: str
    priority: str

    assigned_to: Optional[int] = None
    assigned_by: Optional[int] = None
    assigned_at: Optional[datetime] = None

    remarks: Optional[str] = None
    rejection_reason: Optional[str] = None
    information_requested: Optional[str] = None

    created_by: Optional[int] = None
    updated_by: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class CollegeApplicationActivityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    college_application_id: int
    action: str
    old_status: Optional[str] = None
    new_status: Optional[str] = None
    remarks: Optional[str] = None
    performed_by: Optional[int] = None
    created_at: Optional[datetime] = None
