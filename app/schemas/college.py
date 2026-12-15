
from typing import Optional, List, Dict, Any

from pydantic import BaseModel, Field, ConfigDict


class CollegeCreate(BaseModel):
    # Required only for super_admin.
    # Admin and college_portal tenant_id is taken from JWT.
    tenant_id: Optional[int] = Field(default=None, gt=0)

    institution_name: str = Field(min_length=2, max_length=255)
    college_code: Optional[str] = Field(default=None, max_length=100)

    logo_url: Optional[str] = Field(default=None, max_length=500)
    cover_image_url: Optional[str] = Field(default=None, max_length=500)
    description: Optional[str] = None

    email: Optional[str] = Field(default=None, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=30)
    alternate_phone: Optional[str] = Field(default=None, max_length=30)
    website: Optional[str] = Field(default=None, max_length=500)
    contact_person: Optional[str] = Field(default=None, max_length=255)

    address: Optional[str] = None
    city: Optional[str] = Field(default=None, max_length=100)
    state: Optional[str] = Field(default=None, max_length=100)
    country: Optional[str] = Field(default=None, max_length=100)
    postal_code: Optional[str] = Field(default=None, max_length=20)

    affiliation: Optional[List[Any]] = None
    accreditation: Optional[List[Any]] = None
    approvals: Optional[List[Any]] = None
    recognition: Optional[List[Any]] = None

    facilities: Optional[List[Any]] = None
    hostel_details: Optional[Dict[str, Any]] = None
    placement_details: Optional[Dict[str, Any]] = None

    brochure_url: Optional[str] = Field(default=None, max_length=500)
    admission_guidelines: Optional[str] = None

    is_active: bool = True
    publication_status: str = "draft"


class CollegeUpdate(BaseModel):
    institution_name: Optional[str] = Field(
        default=None,
        min_length=2,
        max_length=255,
    )
    college_code: Optional[str] = Field(default=None, max_length=100)

    logo_url: Optional[str] = Field(default=None, max_length=500)
    cover_image_url: Optional[str] = Field(default=None, max_length=500)
    description: Optional[str] = None

    email: Optional[str] = Field(default=None, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=30)
    alternate_phone: Optional[str] = Field(default=None, max_length=30)
    website: Optional[str] = Field(default=None, max_length=500)
    contact_person: Optional[str] = Field(default=None, max_length=255)

    address: Optional[str] = None
    city: Optional[str] = Field(default=None, max_length=100)
    state: Optional[str] = Field(default=None, max_length=100)
    country: Optional[str] = Field(default=None, max_length=100)
    postal_code: Optional[str] = Field(default=None, max_length=20)

    affiliation: Optional[List[Any]] = None
    accreditation: Optional[List[Any]] = None
    approvals: Optional[List[Any]] = None
    recognition: Optional[List[Any]] = None

    facilities: Optional[List[Any]] = None
    hostel_details: Optional[Dict[str, Any]] = None
    placement_details: Optional[Dict[str, Any]] = None

    brochure_url: Optional[str] = Field(default=None, max_length=500)
    admission_guidelines: Optional[str] = None


class CollegeStatusUpdate(BaseModel):
    is_active: Optional[bool] = None
    publication_status: Optional[str] = None


class CollegeUserAssign(BaseModel):
    user_id: int = Field(gt=0)


class CollegeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    institution_name: str
    college_code: Optional[str] = None
    logo_url: Optional[str] = None
    cover_image_url: Optional[str] = None
    description: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    alternate_phone: Optional[str] = None
    website: Optional[str] = None
    contact_person: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    postal_code: Optional[str] = None
    affiliation: Optional[List[Any]] = None
    accreditation: Optional[List[Any]] = None
    approvals: Optional[List[Any]] = None
    recognition: Optional[List[Any]] = None
    facilities: Optional[List[Any]] = None
    hostel_details: Optional[Dict[str, Any]] = None
    placement_details: Optional[Dict[str, Any]] = None
    brochure_url: Optional[str] = None
    admission_guidelines: Optional[str] = None
    is_active: bool
    publication_status: str



class CampusCreate(BaseModel):
    college_id: int = Field(gt=0)

    campus_name: str = Field(min_length=2, max_length=255)
    campus_code: Optional[str] = Field(default=None, max_length=100)

    campus_type: Optional[str] = Field(default=None, max_length=50)
    description: Optional[str] = None

    email: Optional[str] = Field(default=None, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=30)
    contact_person: Optional[str] = Field(default=None, max_length=255)

    address: Optional[str] = None
    city: Optional[str] = Field(default=None, max_length=100)
    state: Optional[str] = Field(default=None, max_length=100)
    country: Optional[str] = Field(default=None, max_length=100)
    postal_code: Optional[str] = Field(default=None, max_length=20)

    facilities: Optional[List[Any]] = None
    infrastructure_details: Optional[Dict[str, Any]] = None


class CampusUpdate(BaseModel):
    campus_name: Optional[str] = Field(
        default=None,
        min_length=2,
        max_length=255,
    )
    campus_code: Optional[str] = Field(default=None, max_length=100)

    campus_type: Optional[str] = Field(default=None, max_length=50)
    description: Optional[str] = None

    email: Optional[str] = Field(default=None, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=30)
    contact_person: Optional[str] = Field(default=None, max_length=255)

    address: Optional[str] = None
    city: Optional[str] = Field(default=None, max_length=100)
    state: Optional[str] = Field(default=None, max_length=100)
    country: Optional[str] = Field(default=None, max_length=100)
    postal_code: Optional[str] = Field(default=None, max_length=20)

    facilities: Optional[List[Any]] = None
    infrastructure_details: Optional[Dict[str, Any]] = None


class CampusStatusUpdate(BaseModel):
    is_active: bool


class CampusOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    college_id: int

    campus_name: str
    campus_code: Optional[str] = None
    campus_type: Optional[str] = None
    description: Optional[str] = None

    email: Optional[str] = None
    phone: Optional[str] = None
    contact_person: Optional[str] = None

    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    postal_code: Optional[str] = None

    facilities: Optional[List[Any]] = None
    infrastructure_details: Optional[Dict[str, Any]] = None

    is_active: bool
