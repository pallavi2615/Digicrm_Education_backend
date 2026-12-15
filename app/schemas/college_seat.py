
from typing import Optional, Literal
from pydantic import BaseModel, Field, ConfigDict, model_validator


SeatCategory = Literal["General", "OBC", "SC", "ST", "EWS", "Other"]
SeatQuota = Literal[
    "All India",
    "State",
    "Management",
    "NRI",
    "Institutional",
    "Other",
]
SeatGender = Literal["Male", "Female", "Other"]


class CollegeSeatMatrixCreate(BaseModel):
    college_id: int = Field(gt=0)
    academic_session_id: int = Field(gt=0)
    program_id: int = Field(gt=0)

    category: SeatCategory = "General"
    quota: SeatQuota = "All India"
    gender: SeatGender = "Male"

    total_seats: int = Field(ge=0)
    reserved_seats: int = Field(default=0, ge=0)

    is_active: bool = True

    @model_validator(mode="after")
    def validate_seats(self):
        if self.reserved_seats > self.total_seats:
            raise ValueError(
                "reserved_seats cannot exceed total_seats"
            )
        return self


class CollegeSeatMatrixUpdate(BaseModel):
    category: Optional[SeatCategory] = None
    quota: Optional[SeatQuota] = None
    gender: Optional[SeatGender] = None

    total_seats: Optional[int] = Field(default=None, ge=0)
    reserved_seats: Optional[int] = Field(default=None, ge=0)

    is_active: Optional[bool] = None


class CollegeSeatStatusUpdate(BaseModel):
    is_active: bool


class CollegeSeatAllocationRequest(BaseModel):
    action: Literal["allocate", "release"]
    seats: int = Field(gt=0)


class CollegeSeatMatrixOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    college_id: int
    academic_session_id: int
    program_id: int

    category: str
    quota: str
    gender: str

    total_seats: int
    reserved_seats: int
    allocated_seats: int
    available_seats: int

    is_active: bool
