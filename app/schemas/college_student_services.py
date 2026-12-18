from datetime import date, datetime
from decimal import Decimal
from typing import Optional, Literal
from pydantic import BaseModel, Field, ConfigDict


class BatchCreate(BaseModel):
    college_id: int = Field(gt=0)
    program_id: Optional[int] = Field(default=None, gt=0)
    academic_session_id: Optional[int] = Field(default=None, gt=0)
    batch_code: str = Field(min_length=1, max_length=80)
    batch_name: str = Field(min_length=1, max_length=150)
    section: Optional[str] = Field(default=None, max_length=100)
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    capacity: int = Field(default=0, ge=0)
    remarks: Optional[str] = None


class BatchUpdate(BaseModel):
    program_id: Optional[int] = Field(default=None, gt=0)
    academic_session_id: Optional[int] = Field(default=None, gt=0)
    batch_name: Optional[str] = Field(default=None, min_length=1, max_length=150)
    section: Optional[str] = Field(default=None, max_length=100)
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    capacity: Optional[int] = Field(default=None, ge=0)
    is_active: Optional[bool] = None
    remarks: Optional[str] = None


class BatchAssignStudent(BaseModel):
    college_student_id: int = Field(gt=0)


class FeeStructureCreate(BaseModel):
    college_id: int = Field(gt=0)
    program_id: Optional[int] = Field(default=None, gt=0)
    academic_session_id: Optional[int] = Field(default=None, gt=0)
    fee_code: str = Field(min_length=1, max_length=80)
    fee_name: str = Field(min_length=1, max_length=180)
    fee_type: str = Field(default="tuition", max_length=50)
    amount: Decimal = Field(gt=0)
    frequency: Literal["one_time", "semester", "yearly", "monthly"] = "one_time"
    due_date: Optional[date] = None
    description: Optional[str] = None
    is_mandatory: bool = True


class FeeStructureUpdate(BaseModel):
    fee_name: Optional[str] = Field(default=None, min_length=1, max_length=180)
    fee_type: Optional[str] = Field(default=None, max_length=50)
    amount: Optional[Decimal] = Field(default=None, gt=0)
    frequency: Optional[Literal["one_time", "semester", "yearly", "monthly"]] = None
    due_date: Optional[date] = None
    description: Optional[str] = None
    is_mandatory: Optional[bool] = None
    is_active: Optional[bool] = None


class AssignFee(BaseModel):
    fee_structure_id: int = Field(gt=0)
    amount: Optional[Decimal] = Field(default=None, gt=0)
    discount_amount: Decimal = Field(default=Decimal("0.00"), ge=0)
    due_date: Optional[date] = None
    remarks: Optional[str] = None


class FeePaymentCreate(BaseModel):
    amount: Decimal = Field(gt=0)
    mode: Literal["cash", "upi", "card", "bank", "cheque"] = "cash"
    reference: Optional[str] = Field(default=None, max_length=100)
    paid_on: Optional[date] = None
    note: Optional[str] = None


class ScholarshipCreate(BaseModel):
    college_id: int = Field(gt=0)
    scholarship_code: str = Field(min_length=1, max_length=80)
    scholarship_name: str = Field(min_length=1, max_length=180)
    scholarship_type: Literal["percentage", "fixed"] = "percentage"
    value: Decimal = Field(gt=0)
    max_amount: Optional[Decimal] = Field(default=None, gt=0)
    eligibility_criteria: Optional[str] = None
    description: Optional[str] = None


class ScholarshipUpdate(BaseModel):
    scholarship_name: Optional[str] = Field(default=None, min_length=1, max_length=180)
    scholarship_type: Optional[Literal["percentage", "fixed"]] = None
    value: Optional[Decimal] = Field(default=None, gt=0)
    max_amount: Optional[Decimal] = Field(default=None, gt=0)
    eligibility_criteria: Optional[str] = None
    description: Optional[str] = None
    is_active: Optional[bool] = None


class StudentScholarshipApply(BaseModel):
    scholarship_id: int = Field(gt=0)
    requested_amount: Optional[Decimal] = Field(default=None, gt=0)
    application_note: Optional[str] = None


class ScholarshipDecision(BaseModel):
    status: Literal["approved", "rejected"]
    approved_amount: Optional[Decimal] = Field(default=None, ge=0)
    decision_note: Optional[str] = None


class ORMOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
