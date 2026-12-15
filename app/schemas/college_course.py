
from decimal import Decimal
from typing import Optional, List, Dict, Any, Literal

from pydantic import BaseModel, Field, ConfigDict


class CollegeProgramCreate(BaseModel):
    college_id: int = Field(gt=0)
    campus_id: Optional[int] = Field(default=None, gt=0)

    program_name: str = Field(min_length=2, max_length=255)
    program_code: Optional[str] = Field(default=None, max_length=100)

    program_type: Literal[
        "UG", "PG", "Diploma", "Certificate", "Doctorate", "Other"
    ] = "UG"

    category: Optional[str] = Field(default=None, max_length=100)
    specialization: List[str] = Field(default_factory=list)

    description: Optional[str] = None

    duration_value: int = Field(default=4, ge=1)
    duration_unit: Literal["months", "years", "semesters"] = "years"

    study_mode: Literal[
        "Offline", "Online", "Hybrid", "Distance"
    ] = "Offline"

    eligibility_criteria: Optional[str] = None
    minimum_percentage: Optional[Decimal] = Field(
        default=None, ge=0, le=100
    )

    entrance_exam_required: bool = False
    entrance_exams: List[str] = Field(default_factory=list)

    total_fee: Decimal = Field(default=0, ge=0)
    currency: str = Field(default="INR", max_length=10)
    fee_structure: Dict[str, Any] = Field(default_factory=dict)

    required_documents: List[Any] = Field(default_factory=list)
    scholarship_details: List[Any] = Field(default_factory=list)

    syllabus: Optional[str] = None
    learning_outcomes: List[str] = Field(default_factory=list)

    is_active: bool = True
    is_published: bool = False
    application_visible: bool = True


class CollegeProgramUpdate(BaseModel):
    campus_id: Optional[int] = Field(default=None, gt=0)

    program_name: Optional[str] = Field(
        default=None, min_length=2, max_length=255
    )
    program_code: Optional[str] = Field(default=None, max_length=100)

    program_type: Optional[
        Literal["UG", "PG", "Diploma", "Certificate", "Doctorate", "Other"]
    ] = None

    category: Optional[str] = Field(default=None, max_length=100)
    specialization: Optional[List[str]] = None

    description: Optional[str] = None

    duration_value: Optional[int] = Field(default=None, ge=1)
    duration_unit: Optional[
        Literal["months", "years", "semesters"]
    ] = None

    study_mode: Optional[
        Literal["Offline", "Online", "Hybrid", "Distance"]
    ] = None

    eligibility_criteria: Optional[str] = None
    minimum_percentage: Optional[Decimal] = Field(
        default=None, ge=0, le=100
    )

    entrance_exam_required: Optional[bool] = None
    entrance_exams: Optional[List[str]] = None

    total_fee: Optional[Decimal] = Field(default=None, ge=0)
    currency: Optional[str] = Field(default=None, max_length=10)
    fee_structure: Optional[Dict[str, Any]] = None

    required_documents: Optional[List[Any]] = None
    scholarship_details: Optional[List[Any]] = None

    syllabus: Optional[str] = None
    learning_outcomes: Optional[List[str]] = None

    is_active: Optional[bool] = None
    is_published: Optional[bool] = None
    application_visible: Optional[bool] = None


class CollegeProgramStatusUpdate(BaseModel):
    is_active: bool


class CollegeProgramPublishUpdate(BaseModel):
    is_published: bool


class CollegeProgramOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    college_id: int
    campus_id: Optional[int] = None

    program_name: str
    program_code: Optional[str] = None
    program_type: str
    category: Optional[str] = None
    specialization: Optional[List[str]] = None

    description: Optional[str] = None

    duration_value: int
    duration_unit: str
    study_mode: str

    eligibility_criteria: Optional[str] = None
    minimum_percentage: Optional[Decimal] = None

    entrance_exam_required: bool
    entrance_exams: Optional[List[str]] = None

    total_fee: Decimal
    currency: str
    fee_structure: Optional[Dict[str, Any]] = None

    required_documents: Optional[List[Any]] = None
    scholarship_details: Optional[List[Any]] = None

    syllabus: Optional[str] = None
    learning_outcomes: Optional[List[str]] = None

    is_active: bool
    is_published: bool
    application_visible: bool
