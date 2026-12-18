from datetime import date, datetime
from decimal import Decimal
from typing import Optional, Literal
from pydantic import BaseModel, Field, ConfigDict, EmailStr


class PartnerCreate(BaseModel):
    partner_code: str = Field(min_length=2, max_length=50)
    partner_name: str = Field(min_length=2, max_length=255)
    partner_type: Literal["agency", "consultant", "institution", "individual"] = "agency"
    contact_person: Optional[str] = None
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    alternate_phone: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = "India"
    commission_type: Literal["percentage", "fixed"] = "percentage"
    commission_value: Decimal = Field(default=Decimal("0"), ge=0)
    contract_start: Optional[date] = None
    contract_end: Optional[date] = None
    notes: Optional[str] = None


class PartnerUpdate(BaseModel):
    partner_name: Optional[str] = None
    partner_type: Optional[Literal["agency", "consultant", "institution", "individual"]] = None
    contact_person: Optional[str] = None
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    alternate_phone: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    commission_type: Optional[Literal["percentage", "fixed"]] = None
    commission_value: Optional[Decimal] = Field(default=None, ge=0)
    contract_start: Optional[date] = None
    contract_end: Optional[date] = None
    status: Optional[Literal["pending", "active", "inactive", "rejected"]] = None
    notes: Optional[str] = None


class PartnerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    tenant_id: int
    partner_code: str
    partner_name: str
    partner_type: str
    contact_person: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    commission_type: str
    commission_value: Decimal
    contract_start: Optional[date] = None
    contract_end: Optional[date] = None
    status: str
    notes: Optional[str] = None
    created_at: Optional[datetime] = None


class AgentCreate(BaseModel):
    agent_code: str = Field(min_length=2, max_length=50)
    full_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    phone: Optional[str] = None
    partner_id: Optional[int] = Field(default=None, gt=0)
    agent_type: Literal["agent", "sub_agent"] = "agent"
    commission_type: Literal["percentage", "fixed"] = "percentage"
    commission_value: Decimal = Field(default=Decimal("0"), ge=0)
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    notes: Optional[str] = None


class AgentUpdate(BaseModel):
    partner_id: Optional[int] = None
    agent_type: Optional[Literal["agent", "sub_agent"]] = None
    commission_type: Optional[Literal["percentage", "fixed"]] = None
    commission_value: Optional[Decimal] = Field(default=None, ge=0)
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    status: Optional[Literal["active", "inactive", "suspended"]] = None
    notes: Optional[str] = None


class AgentOut(BaseModel):
    id: int
    tenant_id: int
    user_id: int
    partner_id: Optional[int] = None
    agent_code: str
    agent_type: str
    full_name: str
    email: str
    phone: Optional[str] = None
    commission_type: str
    commission_value: Decimal
    status: str
    city: Optional[str] = None
    state: Optional[str] = None
    created_at: Optional[datetime] = None


class LinkCollege(BaseModel):
    college_id: int = Field(gt=0)


class AssignAgentPartner(BaseModel):
    partner_id: Optional[int] = Field(default=None, gt=0)


class LinkOut(BaseModel):
    id: int
    tenant_id: int
    partner_id: Optional[int] = None
    agent_id: Optional[int] = None
    college_id: int
    status: str
    created_at: Optional[datetime] = None
