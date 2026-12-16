
from datetime import date, datetime
from typing import Optional, Literal

from pydantic import BaseModel, Field, ConfigDict


StudentStatus = Literal[
    "active",
    "inactive",
    "graduated",
    "alumni",
    "transferred",
    "dropped",
]


class CollegeStudentCreate(BaseModel):
    admission_id: int = Field(gt=0)

    roll_number: Optional[str] = Field(
        default=None,
        max_length=100,
    )

    batch_name: Optional[str] = Field(
        default=None,
        max_length=150,
    )

    section: Optional[str] = Field(
        default=None,
        max_length=100,
    )

    internal_notes: Optional[str] = None


class CollegeStudentUpdate(BaseModel):
    roll_number: Optional[str] = Field(
        default=None,
        max_length=100,
    )

    batch_name: Optional[str] = Field(
        default=None,
        max_length=150,
    )

    section: Optional[str] = Field(
        default=None,
        max_length=100,
    )

    internal_notes: Optional[str] = None

    portal_access_enabled: Optional[bool] = None


class CollegeStudentAcademicUpdate(BaseModel):
    program_id: Optional[int] = Field(default=None, gt=0)

    academic_session_id: Optional[int] = Field(
        default=None,
        gt=0,
    )

    campus_id: Optional[int] = Field(
        default=None,
        gt=0,
    )

    roll_number: Optional[str] = Field(
        default=None,
        max_length=100,
    )

    batch_name: Optional[str] = Field(
        default=None,
        max_length=150,
    )

    section: Optional[str] = Field(
        default=None,
        max_length=100,
    )


class CollegeStudentStatusUpdate(BaseModel):
    student_status: StudentStatus

    remarks: Optional[str] = None


class CollegeStudentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    college_id: int
    campus_id: Optional[int] = None

    college_application_id: int
    admission_id: int
    student_profile_id: int

    program_id: Optional[int] = None
    academic_session_id: Optional[int] = None

    enrollment_number: str
    roll_number: Optional[str] = None
    batch_name: Optional[str] = None
    section: Optional[str] = None

    student_status: str
    portal_access_enabled: bool
    internal_notes: Optional[str] = None

    created_by: Optional[int] = None
    updated_by: Optional[int] = None

    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class CollegeStudentActivityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    college_student_id: int
    action: str
    old_value: Optional[str] = None
    new_value: Optional[str] = None
    remarks: Optional[str] = None
    performed_by: Optional[int] = None
    created_at: Optional[datetime] = None
