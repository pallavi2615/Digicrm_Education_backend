from datetime import datetime
from typing import Optional, List, Any
from pydantic import BaseModel, ConfigDict, Field, IPvAnyAddress, field_validator, model_validator


class BanxxPersonalLoanSubmit(BaseModel):
    """Consent and customer fields required by Banxx Personal Loans Create Lead API."""
    pincode: str = Field(..., min_length=6, max_length=6)
    employment_status: int = Field(..., ge=1, le=2, alias="employmentStatus")
    consent_date: datetime = Field(..., alias="consumerConsentDate")
    consent_ip: IPvAnyAddress = Field(..., alias="consumerConsentIp")
    credit_score_class: Optional[int] = Field(None, ge=1, le=3, alias="creditScoreClass")
    gl_intent: Optional[int] = Field(None, ge=1, le=2, alias="glIntent")
    employer_name: Optional[str] = Field(None, max_length=200, alias="employerName")
    office_pincode: Optional[str] = Field(None, min_length=6, max_length=6, alias="officePincode")
    business_registration_type: Optional[int] = Field(None, ge=1, le=8, alias="businessRegistrationType")
    residence_type: Optional[int] = Field(None, ge=1, le=2, alias="residenceType")
    business_entity_type: Optional[int] = Field(None, ge=1, le=4, alias="businessEntityType")
    business_current_turnover: Optional[int] = Field(None, ge=2, le=4, alias="businessCurrentTurnover")
    business_years: Optional[int] = Field(None, ge=1, le=3, alias="businessYears")
    business_account: Optional[int] = Field(None, ge=1, le=2, alias="businessAccount")
    wait_for_all_offers: int = Field(0, ge=0, le=2, alias="waitForAllOffers")
    utm_id: Optional[str] = None
    utm_campaign: Optional[str] = None
    utm_source: Optional[str] = None
    utm_medium: Optional[str] = None
    utm_content: Optional[str] = None
    utm_term: Optional[str] = None
    pid: Optional[str] = None
    sub_id1: Optional[str] = None
    sub_id2: Optional[str] = None
    sub_id3: Optional[str] = None

    model_config = ConfigDict(populate_by_name=True)

    @field_validator("pincode", "office_pincode")
    @classmethod
    def validate_pincode(cls, value):
        if value is not None and not value.isdigit():
            raise ValueError("Pincode must contain digits only")
        return value

    @model_validator(mode="after")
    def validate_employment_fields(self):
        if self.employment_status == 1 and (not self.employer_name or not self.office_pincode):
            raise ValueError("employerName and officePincode are required for salaried applicants")
        if self.employment_status == 2:
            required = [self.business_registration_type]
            if self.business_registration_type != 8:
                required += [self.residence_type, self.business_entity_type,
                             self.business_current_turnover, self.business_years, self.business_account]
            if any(v is None for v in required):
                raise ValueError("Required self-employed business fields are missing")
        return self


class PlatformLenderCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    short_code: str = Field(..., min_length=2, max_length=20)
    bank_type: str = Field("Bank", max_length=50)
    logo_url: Optional[str] = None
    website: Optional[str] = None
    supported_products: List[str] = Field(default_factory=list)
    min_ticket_size: Optional[float] = Field(None, ge=0)
    max_ticket_size: Optional[float] = Field(None, ge=0)
    min_tenure_months: Optional[int] = Field(None, ge=1, le=360)
    max_tenure_months: Optional[int] = Field(None, ge=1, le=360)
    interest_rate_min: Optional[float] = Field(None, ge=0, le=50)
    interest_rate_max: Optional[float] = Field(None, ge=0, le=50)
    processing_fee_pct: Optional[float] = Field(None, ge=0, le=10)
    payout_percentage: float = Field(1, gt=0, le=10)
    payout_cycle: str = "monthly"
    notes: Optional[str] = None


    @model_validator(mode="after")
    def validate_limits(self):
        self.name = self.name.strip()
        self.short_code = self.short_code.strip()
        if len(self.name) < 2 or len(self.short_code) < 2:
            raise ValueError("Lender name and short code must contain at least two characters")
        for lower, upper, label in (
            (self.min_ticket_size, self.max_ticket_size, "ticket size"),
            (self.min_tenure_months, self.max_tenure_months, "tenure"),
            (self.interest_rate_min, self.interest_rate_max, "interest rate"),
        ):
            if lower is not None and upper is not None and lower > upper:
                raise ValueError(f"Minimum {label} must be at most the maximum")
        return self


class PlatformLenderResponse(PlatformLenderCreate):
    id: int
    is_active: bool
    model_config = ConfigDict(from_attributes=True)


class BanxxOfferResponse(BaseModel):
    id: int
    provider_lender_id: int
    lender_name: str
    lender_logo: Optional[str] = None
    offer_amount_up_to: Optional[str] = None
    offer_tenure: Optional[str] = None
    offer_interest_rate: Optional[str] = None
    offer_processing_fees: Optional[str] = None
    kfs_url: Optional[str] = None
    disbursed_date: Optional[str] = None
    disbursed_amount: Optional[str] = None
    rejection_reason: Optional[str] = None
    status: Optional[str] = None
    offer_link: Optional[str] = None
    is_unmatched: bool
    model_config = ConfigDict(from_attributes=True)


class BanxxSubmitResponse(BaseModel):
    mapping_id: int
    provider_lead_id: str
    message: str
    offers: List[BanxxOfferResponse] = []
    redirection_url: Optional[str] = None
