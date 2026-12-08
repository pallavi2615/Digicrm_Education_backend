
from typing import Any, Optional

from pydantic import BaseModel, Field, ConfigDict


class FormVersionCreate(BaseModel):
    tenant_id: Optional[int] = None


class SectionCreate(BaseModel):
    key: str = Field(..., min_length=2, max_length=100)
    label: str = Field(..., min_length=2, max_length=200)
    description: Optional[str] = None
    sort_order: int = 0
    is_active: bool = True


class SectionUpdate(BaseModel):
    key: Optional[str] = Field(
        None,
        min_length=2,
        max_length=100
    )
    label: Optional[str] = Field(None, max_length=200)
    description: Optional[str] = None
    sort_order: Optional[int] = None
    is_active: Optional[bool] = None


class FieldCreate(BaseModel):
    section_id: int
    key: str = Field(..., min_length=2, max_length=100)
    label: str = Field(..., min_length=2, max_length=200)
    field_type: str = "text"
    placeholder: Optional[str] = None
    help_text: Optional[str] = None
    is_required: bool = False
    sort_order: int = 0
    options: list[Any] = Field(default_factory=list)
    validation: dict[str, Any] = Field(default_factory=dict)
    conditional_rules: dict[str, Any] = Field(default_factory=dict)
    maps_to_profile_field: Optional[str] = None


class FieldUpdate(BaseModel):
    label: Optional[str] = None
    field_type: Optional[str] = None
    placeholder: Optional[str] = None
    help_text: Optional[str] = None
    is_required: Optional[bool] = None
    is_active: Optional[bool] = None
    sort_order: Optional[int] = None
    options: Optional[list[Any]] = None
    validation: Optional[dict[str, Any]] = None
    conditional_rules: Optional[dict[str, Any]] = None
    maps_to_profile_field: Optional[str] = None


class StudentDraftCreate(BaseModel):
    tenant_id: Optional[int] = None
    form_data: dict[str, Any] = Field(default_factory=dict)


class StudentDraftUpdate(BaseModel):
    form_data: dict[str, Any]


class StudentFinalSubmit(BaseModel):
    tenant_id: Optional[int] = None
    submission_id: Optional[int] = None
    form_data: dict[str, Any]


class DuplicateCheckRequest(BaseModel):
    email: Optional[str] = None
    phone: Optional[str] = None
    tenant_id: Optional[int] = None


class StudentFormConfigResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    version_no: int
    status: str
