from datetime import date
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict, model_validator


class CollegeAcademicSessionCreate(BaseModel):
    college_id: int = Field(gt=0)
    session_name: str = Field(min_length=2, max_length=100)
    start_date: date
    end_date: date
    admission_start_date: Optional[date] = None
    admission_end_date: Optional[date] = None
    application_start_date: Optional[date] = None
    application_end_date: Optional[date] = None
    is_active: bool = True

    @model_validator(mode="after")
    def validate_dates(self):
        if self.end_date <= self.start_date:
            raise ValueError("end_date must be after start_date")
        for start_key, end_key, label in [
            ("admission_start_date", "admission_end_date", "Admission"),
            ("application_start_date", "application_end_date", "Application"),
        ]:
            start = getattr(self, start_key)
            end = getattr(self, end_key)
            if start and end and end < start:
                raise ValueError(f"{label} end date must be on or after start date")
        return self


class CollegeAcademicSessionUpdate(BaseModel):
    session_name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    admission_start_date: Optional[date] = None
    admission_end_date: Optional[date] = None
    application_start_date: Optional[date] = None
    application_end_date: Optional[date] = None
    is_active: Optional[bool] = None


class CollegeAcademicSessionStatusUpdate(BaseModel):
    is_active: bool


class CollegeIntakeCreate(BaseModel):
    college_id: int = Field(gt=0)
    academic_session_id: int = Field(gt=0)
    program_id: int = Field(gt=0)
    intake_code: Optional[str] = Field(default=None, max_length=100)
    intake_capacity: int = Field(ge=0)
    reserved_seats: int = Field(default=0, ge=0)
    filled_seats: int = Field(default=0, ge=0)
    is_active: bool = True

    @model_validator(mode="after")
    def validate_seats(self):
        if self.reserved_seats + self.filled_seats > self.intake_capacity:
            raise ValueError("reserved_seats + filled_seats cannot exceed intake_capacity")
        return self


class CollegeIntakeUpdate(BaseModel):
    intake_code: Optional[str] = Field(default=None, max_length=100)
    intake_capacity: Optional[int] = Field(default=None, ge=0)
    reserved_seats: Optional[int] = Field(default=None, ge=0)
    filled_seats: Optional[int] = Field(default=None, ge=0)
    is_active: Optional[bool] = None


class CollegeIntakeStatusUpdate(BaseModel):
    is_active: bool


class CollegeIntakeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    college_id: int
    academic_session_id: int
    program_id: int
    intake_code: Optional[str] = None
    intake_capacity: int
    reserved_seats: int
    filled_seats: int
    available_seats: int
    is_active: bool
