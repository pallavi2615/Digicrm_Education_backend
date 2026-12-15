from datetime import date
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field


# ============================================================
# COURSE MASTER
# ============================================================
class CourseCreate(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    code: str = Field(min_length=2, max_length=50)
    mode: str = "Offline"
    duration_months: int = Field(default=6, ge=1)
    fee: Decimal = Field(default=0, ge=0)
    description: Optional[str] = None
    is_active: bool = True


class CourseUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=255)
    code: Optional[str] = Field(default=None, min_length=2, max_length=50)
    mode: Optional[str] = None
    duration_months: Optional[int] = Field(default=None, ge=1)
    fee: Optional[Decimal] = Field(default=None, ge=0)
    description: Optional[str] = None
    is_active: Optional[bool] = None


# ============================================================
# ACADEMIC YEAR
# ============================================================
class AcademicYearCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    start_date: date
    end_date: date
    is_current: bool = False
    is_active: bool = True


# ============================================================
# SEMESTER
# ============================================================
class SemesterCreate(BaseModel):
    course_id: int = Field(gt=0)
    academic_year_id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=100)
    semester_number: int = Field(ge=1)
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    is_active: bool = True


# ============================================================
# SEAT MANAGEMENT
# ============================================================
class SeatCreate(BaseModel):
    course_id: int = Field(gt=0)
    branch_id: Optional[int] = Field(default=None, gt=0)
    academic_year_id: Optional[int] = Field(default=None, gt=0)
    intake_capacity: int = Field(ge=0)
    reserved_seats: int = Field(default=0, ge=0)
    filled_seats: int = Field(default=0, ge=0)
    waitlist_count: int = Field(default=0, ge=0)
    is_active: bool = True
