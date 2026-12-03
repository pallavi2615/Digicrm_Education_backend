"""
Loan-product configuration  –  ONE place that says, per loan type:

  • which extra fields the application form must show (property details for a home loan,
    business details for a business loan, vehicle details for an auto loan, ...)
  • which documents are required / optional (and when they become required)
  • amount / tenure / indicative-rate limits
  • co-applicant policy and LTV guard

The frontend renders the form from GET /fintech/loan-products, the document checklist and
submission-readiness use the same config, so "what the form asks" and "what is checked at
submission" can never drift apart.

Pure python – no DB, no FastAPI – so it is easy to unit-test and to extend: to add a product
(e.g. "Two-wheeler loan") add one entry to PRODUCTS and, if needed, aliases in ALIASES.
"""

from __future__ import annotations

from datetime import date, datetime
from math import isfinite
from typing import Any, Callable, Dict, List, Optional

# ───────────────────────── loan type names ─────────────────────────
ALIASES: Dict[str, tuple] = {
    "personal":  ("personal", "personal loan", "pl", "instant loan", "salary advance"),
    "home":      ("home", "home loan", "housing", "housing loan", "home finance"),
    "business":  ("business", "business loan", "msme", "msme loan", "sme", "sme loan", "working capital"),
    "lap":       ("lap", "loan against property", "mortgage", "mortgage loan", "property loan"),
    "vehicle":   ("vehicle", "vehicle loan", "auto", "auto loan", "car loan", "two wheeler", "two wheeler loan",
                  "two-wheeler", "bike loan", "commercial vehicle"),
    "gold":      ("gold", "gold loan"),
    "education": ("education", "education loan", "student loan", "study loan"),
}


def normalize_loan_type(value: Optional[str]) -> Optional[str]:
    """'Home Loan' / 'home' / 'Housing' -> 'home'.  Unknown -> None."""
    v = (value or "").strip().lower().replace("_", " ")
    if not v:
        return None
    for key, names in ALIASES.items():
        if v in names:
            return key
    for key in ("gold", "education", "home", "vehicle", "business", "personal"):   # loose contains-match
        if key in v:
            return key
    if "property" in v or "mortgage" in v:
        return "lap"
    return None


# ───────────────────────── document labels ─────────────────────────
DOC_TYPE_LABELS: Dict[str, str] = {
    # identity
    "aadhaar": "Aadhaar Card", "pan": "PAN Card", "voter_id": "Voter ID", "passport": "Passport",
    "driving_license": "Driving License",
    # address
    "utility_bill": "Utility Bill (Electricity/Water)", "rent_agreement": "Rent Agreement",
    "bank_statement_address": "Bank Statement (Address)",
    # income
    "salary_slip": "Salary Slip (Last 3 Months)", "form_16": "Form 16", "itr": "Income Tax Return (ITR)",
    "bank_statement": "Bank Statement (Last 6 Months)", "gst_returns": "GST Returns", "pension_slip": "Pension Slip / PPO",
    "balance_sheet": "Balance Sheet (CA certified)", "profit_loss": "Profit & Loss Account (CA certified)",
    # business
    "gst_certificate": "GST Certificate", "udyam_certificate": "Udyam / MSME Certificate", "shop_act": "Shop & Establishment Licence",
    "partnership_deed": "Partnership Deed / MOA-AOA", "incorporation_certificate": "Certificate of Incorporation",
    "business_proof": "Other Business Proof",
    # property
    "property_papers": "Property Papers", "sale_deed": "Sale Deed", "noc": "NOC (Builder / Society)",
    "sale_agreement": "Sale / Builder-Buyer Agreement", "allotment_letter": "Allotment Letter", "title_deed": "Title Deed / Chain Documents",
    "property_tax_receipt": "Property Tax Receipt", "valuation_report": "Valuation / Technical Report",
    "encumbrance_certificate": "Encumbrance / Search Report", "booking_receipt": "Booking / Down-payment Receipt",
    # vehicle
    "vehicle_quotation": "Vehicle Quotation", "proforma_invoice": "Proforma Invoice", "rc_book": "RC Book",
    "vehicle_insurance": "Vehicle Insurance",
    # gold
    "gold_photos": "Gold Ornaments Photographs", "purchase_invoice": "Gold Purchase Invoice",
    # education
    "admission_letter": "Admission / Offer Letter", "fee_structure": "Fee Structure", "marksheets": "Academic Marksheets",
    "test_score": "Entrance / Language Test Score", "visa": "Visa / I-20 / CAS",
    # other
    "photograph": "Passport Size Photograph", "signature": "Signature", "other": "Other Document",
}


def type_labels(types: List[str]) -> List[Dict[str, str]]:
    return [{"value": t, "label": DOC_TYPE_LABELS.get(t, t.replace("_", " ").title())} for t in types]


# ───────────────────────── small builders ─────────────────────────
def F(key: str, label: str, type: str = "text", *, section: str, target: str = "custom", required: bool = False,
      options: Optional[List[Any]] = None, show_if: Optional[dict] = None, placeholder: str = "",
      help: str = "", unit: str = "", min: Optional[float] = None, max: Optional[float] = None,
      full: bool = False) -> Dict[str, Any]:
    """One form field. target='column' -> a real LoanApplication column, 'custom' -> loan.custom_fields[key]."""
    opts = None
    if options is not None:
        opts = [o if isinstance(o, dict) else {"value": o, "label": o} for o in options]
    d = {"key": key, "label": label, "type": type, "target": target, "section": section, "required": required,
         "options": opts, "show_if": show_if, "placeholder": placeholder, "help": help, "unit": unit,
         "min": min, "max": max, "full": full}
    return {k: v for k, v in d.items() if k == "required" or not (v is None or v == "" or v is False)}


def G(category: str, label: str, types: List[str], *, required: bool = True, when: Optional[dict] = None,
      note: str = "") -> Dict[str, Any]:
    """One document group. `when` makes an optional group REQUIRED once the condition is true."""
    return {"category": category, "label": label, "types": types, "required": required, "when": when, "note": note}


EMP_OPTS = [
    {"value": "salaried", "label": "Salaried"}, {"value": "self_employed", "label": "Self employed"},
    {"value": "business", "label": "Business owner"}, {"value": "retired", "label": "Retired / Pensioner"},
]
SELF_EMP = ["self_employed", "business"]
WORKING = ["salaried", "self_employed", "business"]


def _emp_group(emp: Optional[str]) -> str:
    e = (emp or "").strip().lower()
    if e in ("self_employed", "business", "professional"):
        return "self_employed"
    if e in ("retired", "student"):
        return e
    return "salaried"


# ───────────────────────── shared document groups ─────────────────────────
PAN = lambda **kw: G("pan", "PAN Card", ["pan"], **kw)                                    # noqa: E731
OVD = lambda: G("identity", "Identity & Address Proof (Aadhaar / Voter ID / Passport / DL)",
                ["aadhaar", "voter_id", "passport", "driving_license"])
ADDRESS_OPT = lambda label="Current Address Proof": G("address", label,                   # noqa: E731
                ["utility_bill", "rent_agreement", "bank_statement_address"], required=False,
                note="Optional when the Aadhaar address is current")
PHOTO = lambda **kw: G("photo", "Photograph & Signature", ["photograph", "signature"], **kw)  # noqa: E731
OTHER = lambda: G("other", "Other Documents", ["other"], required=False)


def _income_docs(emp: Optional[str]) -> List[dict]:
    g = _emp_group(emp)
    if g == "self_employed":
        return [
            G("income", "Income Tax Returns (last 2 years)", ["itr"]),
            G("bank", "Bank Statement (last 6–12 months)", ["bank_statement"]),
            G("business_proof", "Business Proof (GST / Udyam / Shop Act)",
              ["gst_certificate", "udyam_certificate", "shop_act", "partnership_deed", "incorporation_certificate", "business_proof"]),
            G("gst", "GST Returns", ["gst_returns"], required=False),
        ]
    if g == "retired":
        return [
            G("income", "Pension / Income Proof", ["pension_slip", "itr", "salary_slip", "form_16"]),
            G("bank", "Bank Statement (last 6 months)", ["bank_statement"]),
        ]
    if g == "student":
        return []
    return [
        G("income", "Salary Slips (last 3 months)", ["salary_slip"]),
        G("bank", "Bank Statement (last 6 months)", ["bank_statement"]),
        G("tax", "Form 16 / ITR", ["form_16", "itr"], required=False),
    ]


# ───────────────────────── employment / income field block (re-used) ─────────────────────────
def _income_fields(*, emp_options=None, income_label="Monthly income (net)", section="Employment & income",
                   require_emp=True, require_income=True) -> List[dict]:
    return [
        F("employment_type", "Employment type", "select", section=section, target="column", required=require_emp,
          options=emp_options or EMP_OPTS),
        F("company_name", "Employer / business name", section=section, target="column", required=False,
          show_if={"field": "employment_type", "in": WORKING}),
        F("designation", "Designation", section=section, target="column",
          show_if={"field": "employment_type", "in": ["salaried"]}),
        F("work_experience", "Total work experience", "number", section=section, target="column", unit="years", min=0, max=60,
          show_if={"field": "employment_type", "in": WORKING}),
        F("monthly_income", income_label, "number", section=section, target="column", required=require_income, unit="₹", min=0),
        F("existing_emis", "Existing EMIs (monthly)", "number", section=section, target="column", unit="₹", min=0,
          help="Total of all running loan / card EMIs"),
    ]


# ═══════════════════════════ THE PRODUCTS ═══════════════════════════
PRODUCTS: Dict[str, Dict[str, Any]] = {}

# ───────── Personal loan ─────────
PRODUCTS["personal"] = {
    "label": "Personal Loan",
    "description": "Unsecured loan for salaried / self-employed applicants. Income-based eligibility.",
    "amount": {"min": 50_000, "max": 4_000_000, "step": 10_000},
    "tenure": {"min": 6, "max": 84, "default": 36},
    "rate": {"min": 10.5, "max": 24.0},
    "co_applicant": "optional",
    "ltv_max": None,
    "fields": _income_fields() + [
        F("residence_type", "Residence type", "select", section="Employment & income",
          options=["Owned", "Rented", "Parental", "Company provided"]),
        F("purpose", "Purpose of loan", "select", section="Loan purpose", target="column",
          options=["Medical", "Wedding", "Travel", "Home renovation", "Debt consolidation", "Education", "Other"]),
    ],
    "documents": lambda emp: [PAN(), OVD(), ADDRESS_OPT()] + _income_docs(emp) + [PHOTO(required=False), OTHER()],
}

# ───────── Home loan ─────────
PRODUCTS["home"] = {
    "label": "Home Loan",
    "description": "Secured loan to buy / construct a house. Needs property details and (usually) a co-applicant.",
    "amount": {"min": 500_000, "max": 100_000_000, "step": 50_000},
    "tenure": {"min": 12, "max": 360, "default": 240},
    "rate": {"min": 8.35, "max": 12.5},
    "co_applicant": "recommended",
    "ltv_max": 90,
    "fields": _income_fields() + [
        F("property_purchase_type", "Purchase type", "select", section="Property details", required=True,
          options=["New (from builder)", "Resale", "Self construction", "Balance transfer"]),
        F("builder_name", "Builder / project name", section="Property details",
          show_if={"field": "property_purchase_type", "in": ["New (from builder)"]}),
        F("property_type", "Property type", "select", section="Property details", target="column", required=True,
          options=["Apartment / Flat", "Independent house / Villa", "Builder floor", "Plot + construction", "Under-construction property"]),
        F("property_value", "Property value", "number", section="Property details", target="column", required=True, unit="₹", min=0),
        F("down_payment", "Own contribution / down payment", "number", section="Property details", target="column", required=True, unit="₹", min=0),
        F("property_address", "Property address", "textarea", section="Property details", target="column", required=True, full=True),
        F("property_doc_available", "Property papers available now", "boolean", section="Property details", target="column",
          help="When ticked, property documents become mandatory"),
        F("purpose", "Purpose", "select", section="Loan purpose", target="column",
          options=["Purchase", "Construction", "Extension / renovation", "Balance transfer + top-up"]),
    ],
    "documents": lambda emp: [PAN(), OVD(), ADDRESS_OPT()] + _income_docs(emp) + [
        G("property", "Sale / Builder-Buyer Agreement", ["sale_agreement", "allotment_letter"], required=False,
          when={"field": "property_doc_available", "equals": True}),
        G("title", "Title / Ownership Documents", ["sale_deed", "property_papers", "title_deed"], required=False,
          when={"field": "property_doc_available", "equals": True}),
        G("property_tax", "Property Tax Receipt / Society NOC", ["property_tax_receipt", "noc"], required=False),
        G("booking", "Booking / Down-payment Receipt", ["booking_receipt"], required=False),
        PHOTO(required=False), OTHER(),
    ],
}

# ───────── Business loan ─────────
PRODUCTS["business"] = {
    "label": "Business Loan",
    "description": "Working-capital / expansion loan for businesses. Needs business details and financials.",
    "amount": {"min": 100_000, "max": 50_000_000, "step": 50_000},
    "tenure": {"min": 6, "max": 120, "default": 36},
    "rate": {"min": 11.0, "max": 24.0},
    "co_applicant": "optional",
    "ltv_max": None,
    "fields": [
        F("employment_type", "Applicant type", "select", section="Business details", target="column", required=True,
          options=[{"value": "business", "label": "Business owner"}, {"value": "self_employed", "label": "Self employed / Professional"}]),
        F("company_name", "Business name", section="Business details", target="column", required=True),
        F("business_constitution", "Constitution", "select", section="Business details", required=True,
          options=["Proprietorship", "Partnership", "LLP", "Private Limited", "Public Limited", "Other"]),
        F("industry", "Industry / nature of business", section="Business details"),
        F("business_vintage_years", "Business vintage", "number", section="Business details", required=True, unit="years", min=0, max=100),
        F("business_premises", "Business premises", "select", section="Business details", options=["Owned", "Rented"]),
        F("annual_turnover", "Annual turnover", "number", section="Financials", required=True, unit="₹", min=0),
        F("annual_profit", "Annual net profit", "number", section="Financials", unit="₹"),
        F("monthly_income", "Average monthly income / drawings", "number", section="Financials", target="column", required=True, unit="₹", min=0),
        F("existing_emis", "Existing EMIs (monthly)", "number", section="Financials", target="column", unit="₹", min=0),
        F("gst_registered", "GST registered", "select", section="Financials", required=True, options=["Yes", "No"]),
        F("gstin", "GSTIN", section="Financials", show_if={"field": "gst_registered", "in": ["Yes"]},
          placeholder="22AAAAA0000A1Z5"),
        F("purpose", "Purpose of loan", "select", section="Loan purpose", target="column",
          options=["Working capital", "Machinery / equipment", "Business expansion", "Inventory purchase", "Other"]),
    ],
    "documents": lambda emp: [
        PAN(), OVD(), ADDRESS_OPT("Business / Residence Address Proof"),
        G("business_proof", "Business Proof (GST / Udyam / Shop Act / Incorporation)",
          ["gst_certificate", "udyam_certificate", "shop_act", "partnership_deed", "incorporation_certificate", "business_proof"]),
        G("income", "Income Tax Returns with computation (last 2 years)", ["itr"]),
        G("bank", "Bank Statement – current account (last 12 months)", ["bank_statement"]),
        G("gst", "GST Returns (last 12 months)", ["gst_returns"], required=False,
          when={"field": "gst_registered", "in": ["Yes"]}),
        G("financials", "Balance Sheet & P&L (CA certified)", ["balance_sheet", "profit_loss"], required=False,
          when={"field": "loan_amount", "gte": 1_000_000}, note="Mandatory for loans of ₹10 lakh and above"),
        PHOTO(required=False), OTHER(),
    ],
}

# ───────── Loan against property ─────────
PRODUCTS["lap"] = {
    "label": "Loan Against Property",
    "description": "Loan secured by an owned property. Needs ownership papers and a valuation.",
    "amount": {"min": 500_000, "max": 100_000_000, "step": 50_000},
    "tenure": {"min": 12, "max": 240, "default": 120},
    "rate": {"min": 9.0, "max": 15.0},
    "co_applicant": "recommended",
    "ltv_max": 65,
    "fields": _income_fields() + [
        F("property_type", "Property type", "select", section="Property being mortgaged", target="column", required=True,
          options=["Residential", "Commercial", "Industrial", "Plot / land"]),
        F("property_ownership", "Ownership", "select", section="Property being mortgaged", required=True,
          options=["Self-owned", "Joint", "Family-owned"]),
        F("property_occupancy", "Occupancy", "select", section="Property being mortgaged",
          options=["Self-occupied", "Rented out", "Vacant"]),
        F("property_value", "Market value of property", "number", section="Property being mortgaged", target="column", required=True, unit="₹", min=0),
        F("property_address", "Property address", "textarea", section="Property being mortgaged", target="column", required=True, full=True),
        F("existing_property_loan", "Existing loan on this property", "select", section="Property being mortgaged", options=["No", "Yes"]),
        F("outstanding_property_loan", "Outstanding amount", "number", section="Property being mortgaged", unit="₹",
          show_if={"field": "existing_property_loan", "in": ["Yes"]}),
        F("property_doc_available", "Property papers available now", "boolean", section="Property being mortgaged", target="column"),
        F("purpose", "Purpose of loan", "select", section="Loan purpose", target="column",
          options=["Business use", "Medical", "Education", "Debt consolidation", "Other"]),
    ],
    "documents": lambda emp: [PAN(), OVD(), ADDRESS_OPT()] + _income_docs(emp) + [
        G("title", "Property Ownership Documents (Sale Deed / Title)", ["sale_deed", "property_papers", "title_deed"]),
        G("property_tax", "Property Tax Receipt", ["property_tax_receipt"]),
        G("valuation", "Valuation / Technical Report", ["valuation_report"], required=False),
        G("encumbrance", "Encumbrance / Search Report", ["encumbrance_certificate"], required=False),
        PHOTO(required=False), OTHER(),
    ],
}

# ───────── Vehicle / auto loan ─────────
PRODUCTS["vehicle"] = {
    "label": "Vehicle Loan",
    "description": "Loan to buy a new / used two-wheeler, car or commercial vehicle.",
    "amount": {"min": 30_000, "max": 10_000_000, "step": 10_000},
    "tenure": {"min": 6, "max": 84, "default": 60},
    "rate": {"min": 8.5, "max": 18.0},
    "co_applicant": "optional",
    "ltv_max": 90,
    "fields": _income_fields() + [
        F("vehicle_type", "Vehicle type", "select", section="Vehicle details", required=True,
          options=["Two-wheeler", "Car", "Commercial vehicle", "Tractor"]),
        F("vehicle_condition", "Condition", "select", section="Vehicle details", required=True, options=["New", "Used"]),
        F("vehicle_make", "Make / brand", section="Vehicle details", required=True),
        F("vehicle_model", "Model / variant", section="Vehicle details", required=True),
        F("vehicle_year", "Manufacturing year", "number", section="Vehicle details", min=1990, max=2100,
          show_if={"field": "vehicle_condition", "in": ["Used"]}),
        F("vehicle_price", "On-road / purchase price", "number", section="Vehicle details", required=True, unit="₹", min=0),
        F("down_payment", "Down payment", "number", section="Vehicle details", target="column", required=True, unit="₹", min=0),
        F("dealer_name", "Dealer / seller", section="Vehicle details"),
    ],
    "documents": lambda emp: [PAN(), OVD(), ADDRESS_OPT()] + _income_docs(emp) + [
        G("vehicle_quote", "Vehicle Quotation / Proforma Invoice", ["vehicle_quotation", "proforma_invoice"]),
        G("rc", "RC Book (used vehicle)", ["rc_book"], required=False, when={"field": "vehicle_condition", "in": ["Used"]}),
        G("vehicle_insurance", "Vehicle Insurance (used vehicle)", ["vehicle_insurance"], required=False),
        PHOTO(required=False), OTHER(),
    ],
}

# ───────── Gold loan ─────────
PRODUCTS["gold"] = {
    "label": "Gold Loan",
    "description": "Small-ticket loan against gold ornaments. No income proof – KYC and gold details only.",
    "amount": {"min": 10_000, "max": 2_500_000, "step": 5_000},
    "tenure": {"min": 3, "max": 36, "default": 12},
    "rate": {"min": 9.0, "max": 24.0},
    "co_applicant": "none",
    "ltv_max": 75,
    "ltv_value_key": "gold_value",
    "fields": [
        F("gold_weight_grams", "Gold weight (net)", "number", section="Gold details", required=True, unit="g", min=0),
        F("gold_purity", "Purity", "select", section="Gold details", required=True, options=["18K", "20K", "22K", "24K"]),
        F("gold_value", "Estimated gold value", "number", section="Gold details", required=True, unit="₹", min=0),
        F("ornaments_description", "Ornament details", "textarea", section="Gold details", full=True),
        F("purpose", "Purpose of loan", "select", section="Loan purpose", target="column",
          options=["Agriculture", "Business", "Medical", "Personal needs", "Other"]),
    ],
    "documents": lambda emp: [
        G("identity", "Identity Proof (Aadhaar / Voter ID / Passport / DL)", ["aadhaar", "voter_id", "passport", "driving_license"]),
        G("pan", "PAN Card", ["pan"], required=False, when={"field": "loan_amount", "gte": 500_000},
          note="Mandatory for loans of ₹5 lakh and above"),
        ADDRESS_OPT(),
        G("gold_docs", "Gold Photographs / Purchase Invoice", ["gold_photos", "purchase_invoice"], required=False),
        PHOTO(required=True), OTHER(),
    ],
}

# ───────── Education loan ─────────
PRODUCTS["education"] = {
    "label": "Education Loan",
    "description": "Loan for tuition and living costs. A co-applicant (parent / guardian) is mandatory.",
    "amount": {"min": 50_000, "max": 15_000_000, "step": 10_000},
    "tenure": {"min": 12, "max": 180, "default": 84},
    "rate": {"min": 9.0, "max": 14.0},
    "co_applicant": "required",
    "ltv_max": None,
    "fields": [
        F("course_name", "Course / programme", section="Course details", required=True),
        F("institution_name", "University / institution", section="Course details", required=True),
        F("study_country", "Study country", "select", section="Course details", required=True,
          options=["India", "USA", "UK", "Canada", "Australia", "Germany", "Other"]),
        F("course_duration_months", "Course duration", "number", section="Course details", required=True, unit="months", min=1, max=120),
        F("admission_status", "Admission status", "select", section="Course details", required=True,
          options=["Confirmed", "Applied / awaiting result", "Not yet applied"]),
        F("course_fee", "Total course fee", "number", section="Course details", required=True, unit="₹", min=0),
        F("living_cost", "Living / other expenses", "number", section="Course details", unit="₹", min=0),
    ],
    "documents": lambda emp: [
        OVD(), PAN(required=False),
        G("admission", "Admission / Offer Letter", ["admission_letter"]),
        G("fee", "Fee Structure", ["fee_structure"]),
        G("academic", "Academic Records (10th / 12th / Graduation)", ["marksheets"]),
        G("test_score", "Entrance / Language Test Score (GRE / GMAT / IELTS / TOEFL)", ["test_score"], required=False),
        G("visa", "Visa / I-20 / CAS (study abroad)", ["visa"], required=False,
          when={"field": "study_country", "not_in": ["india", ""]}),
        G("coapp_income", "Co-applicant Income Proof (Salary Slip / ITR)", ["salary_slip", "itr", "form_16", "bank_statement"]),
        PHOTO(required=False), OTHER(),
    ],
}

# Co-applicant fields (rendered by the form when product["co_applicant"] != "none")
CO_APPLICANT_FIELDS: List[dict] = [
    F("co_applicant_name", "Co-applicant name", section="Co-applicant", target="column"),
    F("co_applicant_relation", "Relationship", "select", section="Co-applicant", target="column",
      options=["Spouse", "Father", "Mother", "Brother", "Sister", "Son / Daughter", "Business partner", "Other"]),
    F("co_applicant_pan", "Co-applicant PAN", section="Co-applicant", target="column", placeholder="ABCDE1234F"),
    F("co_applicant_income", "Co-applicant monthly income", "number", section="Co-applicant", target="column", unit="₹", min=0),
]

DEFAULT_KEY = "personal"
CANONICAL_ORDER = ["personal", "home", "business", "lap", "vehicle", "gold", "education"]


# ───────────────────────── public helpers ─────────────────────────
def product_for(loan_type: Optional[str]) -> Optional[Dict[str, Any]]:
    k = normalize_loan_type(loan_type)
    return {"key": k, **PRODUCTS[k]} if k else None


def canonical_label(loan_type: Optional[str]) -> Optional[str]:
    k = normalize_loan_type(loan_type)
    return PRODUCTS[k]["label"] if k else (loan_type or None)


def product_fields(key: str) -> List[dict]:
    p = PRODUCTS[key]
    fields = list(p["fields"])
    if p["co_applicant"] != "none":
        req = p["co_applicant"] == "required"
        co = [dict(f, required=req and f["key"] in ("co_applicant_name", "co_applicant_relation", "co_applicant_income"))
              for f in CO_APPLICANT_FIELDS]
        fields += co
    return fields


def _cond_true(cond: Optional[dict], get: Callable[[str], Any]) -> bool:
    if not cond:
        return True
    v = get(cond["field"])
    sv = "" if v is None else str(getattr(v, "value", v)).strip().lower()
    if "equals" in cond:
        want = cond["equals"]
        return bool(v) is True if want is True else (sv == str(want).strip().lower())
    if "in" in cond:
        return sv in [str(x).strip().lower() for x in cond["in"]]
    if "not_in" in cond:
        return sv not in [str(x).strip().lower() for x in cond["not_in"]]
    if "gte" in cond:
        try:
            return float(v) >= float(cond["gte"])
        except (TypeError, ValueError):
            return False
    return True


def getter_for_loan(loan: Any) -> Callable[[str], Any]:
    custom = getattr(loan, "custom_fields", None) or {}

    def get(key: str):
        v = getattr(loan, key) if hasattr(loan, key) else custom.get(key)
        return getattr(v, "value", v)
    return get


def getter_for_values(values: Dict[str, Any]) -> Callable[[str], Any]:
    return lambda key: values.get(key)


def document_groups(loan_type: Optional[str], get: Callable[[str], Any], employment: Optional[str] = None) -> List[dict]:
    """Resolved document groups for this loan type: [{category,label,types,required,note,...}]"""
    key = normalize_loan_type(loan_type) or DEFAULT_KEY
    emp = employment if employment is not None else get("employment_type")
    out = []
    for g in PRODUCTS[key]["documents"](emp):
        required = bool(g["required"]) or (g.get("when") is not None and _cond_true(g["when"], get))
        out.append({"category": g["category"], "label": g["label"], "types": g["types"], "required": required,
                    "conditional": g.get("when") is not None, "note": g.get("note", ""),
                    "accepted_documents": type_labels(g["types"])})
    return out


def missing_required_fields(loan: Any) -> List[str]:
    """Labels of product fields that are required, visible and still empty."""
    key = normalize_loan_type(getattr(loan, "loan_type", None))
    if not key:
        return []
    get = getter_for_loan(loan)
    miss = []
    for f in product_fields(key):
        if not f.get("required"):
            continue
        if f.get("show_if") and not _cond_true(f["show_if"], get):
            continue
        v = get(f["key"])
        if v is None or (isinstance(v, str) and not v.strip()):
            miss.append(f["label"])
    return miss


def public_product(key: str) -> Dict[str, Any]:
    p = PRODUCTS[key]
    return {
        "key": key, "label": p["label"], "description": p["description"],
        "aliases": list(ALIASES[key]),
        "amount": p["amount"], "tenure": p["tenure"], "rate": p["rate"],
        "co_applicant": p["co_applicant"], "ltv_max": p.get("ltv_max"), "ltv_value_key": p.get("ltv_value_key"),
        "fields": product_fields(key),
        "criteria": p.get("criteria", {}),
        "documents": {                                  # preview per employment type (conditions left for the preview endpoint)
            emp: document_groups(key, lambda _k: None, emp) for emp in ("salaried", "self_employed", "retired", "student")
        },
    }


def all_public_products() -> List[Dict[str, Any]]:
    return [public_product(k) for k in CANONICAL_ORDER]


# ═══════════════════════════ ELIGIBILITY CRITERIA ═══════════════════════════
# Hard rules per loan type. A loan that fails ANY rule cannot be moved to "Submitted to bank"
# (see submission_readiness).  Tenants can override single values without code changes:
#   tenant.launch_config["loan_criteria"] = {"personal": {"min_income": 20000, "min_cibil": 725}}
CRITERIA: Dict[str, Dict[str, Any]] = {
    "personal": {
        "min_age": 21, "max_age": 60, "max_age_at_maturity": 65,
        "min_income": 15_000, "min_cibil": 700, "max_foir": 55, "min_experience_years": 1,
    },
    "home": {
        "min_age": 21, "max_age": 65, "max_age_at_maturity": 70,
        "min_income": 25_000, "min_cibil": 700, "max_foir": 60, "min_experience_years": 2,
        "ltv_slabs": [[3_000_000, 90], [7_500_000, 80], [None, 75]],     # RBI: <=30L 90%, 30-75L 80%, >75L 75%
    },
    "business": {
        "min_age": 21, "max_age": 65, "max_age_at_maturity": 70,
        "min_income": 20_000, "min_cibil": 680, "max_foir": 65,
        "min_vintage_years": 2, "min_turnover": 1_000_000,
    },
    "lap": {
        "min_age": 25, "max_age": 65, "max_age_at_maturity": 70,
        "min_income": 25_000, "min_cibil": 700, "max_foir": 60, "max_ltv": 65,
    },
    "vehicle": {
        "min_age": 18, "max_age": 65, "max_age_at_maturity": 70,
        "min_income": 15_000, "min_cibil": 650, "max_foir": 60, "max_ltv": 90, "max_vehicle_age_years": 10,
    },
    "gold": {
        "min_age": 18, "max_age": 75, "max_ltv": 75,
    },
    "education": {
        "min_age": 16, "max_age": 35, "min_coapp_income": 20_000,
        "allowed_values": {"admission_status": ["Confirmed", "Applied / awaiting result"]},
    },
}
for _k, _c in CRITERIA.items():
    PRODUCTS[_k]["criteria"] = _c

LTV_BASE_KEY = {"home": "property_value", "lap": "property_value", "vehicle": "vehicle_price", "gold": "gold_value"}
LTV_BASE_NAME = {"property_value": "property value", "vehicle_price": "vehicle price", "gold_value": "gold value"}


def _num(v: Any) -> Optional[float]:
    try:
        value = float(str(v).replace(",", "").replace("₹", "").strip())
        return value if isfinite(value) else None
    except (TypeError, ValueError):
        return None


def _money(n: float) -> str:
    n = float(n)
    if n >= 1e7:
        return f"₹{n / 1e7:g} Cr"
    if n >= 1e5:
        return f"₹{n / 1e5:g} L"
    return f"₹{n:,.0f}"


def _dob(v: Any) -> Optional[date]:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if v in (None, ""):
        return None
    try:
        return datetime.strptime(str(v)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _age(dob: date, today: date) -> float:
    return (today - dob).days / 365.25


def emi_amount(principal: Optional[float], rate: Optional[float], months: Optional[float]) -> Optional[float]:
    if not principal or not months or rate is None:
        return None
    r = rate / 12 / 100
    if r == 0:
        return principal / months
    f = (1 + r) ** months
    return principal * r * f / (f - 1)


def lender_offers(lender: Any, loan_type: Optional[str]) -> bool:
    """'Home' == 'Home Loan' == 'Housing'. A lender with no product list offers everything."""
    raw = [str(p).strip() for p in (getattr(lender, "supported_products", None) or []) if str(p).strip()]
    if not raw or not loan_type:
        return True
    key = normalize_loan_type(loan_type)
    if key and key in {normalize_loan_type(p) for p in raw}:
        return True
    return loan_type.strip().lower() in [p.lower() for p in raw]


def evaluate_criteria(loan_type: Optional[str], get: Callable[[str], Any], *, lender: Any = None,
                      overrides: Optional[dict] = None, today: Optional[date] = None) -> List[Dict[str, Any]]:
    """
    Returns one entry per rule: {id, label, ok, message}.
      ok True  = passes     ok False = FAILS (blocks the next stage)     ok None = cannot be checked yet
    """
    key = normalize_loan_type(loan_type)
    if not key:
        return []
    p = PRODUCTS[key]
    c = {**p.get("criteria", {}), **(overrides or {})}
    today = today or date.today()
    name = p["label"]
    out: List[Dict[str, Any]] = []

    def add(rid: str, label: str, ok: Optional[bool], msg: str):
        out.append({"id": rid, "label": label, "ok": ok, "message": msg})

    amt = _num(get("loan_amount"))
    months = _num(get("tenure_months"))
    rate = _num(get("interest_rate"))
    emp = str(get("employment_type") or "").lower()

    # ── amount / tenure limits ──
    lo, hi = c.get("min_amount", p["amount"]["min"]), c.get("max_amount", p["amount"]["max"])
    if amt is not None:
        ok = lo <= amt <= hi
        add("amount", "Loan amount", ok, f"Loan amount {_money(amt)} is " + (f"within {_money(lo)} – {_money(hi)}" if ok
            else f"outside the {name} range of {_money(lo)} – {_money(hi)}"))
    tlo, thi = c.get("min_tenure", p["tenure"]["min"]), c.get("max_tenure", p["tenure"]["max"])
    if months is not None:
        ok = tlo <= months <= thi
        add("tenure", "Tenure", ok, f"Tenure {months:g} months is " + (f"within {tlo}–{thi} months" if ok
            else f"outside the {name} range of {tlo}–{thi} months"))

    # ── age ──
    if c.get("min_age") or c.get("max_age"):
        dob = _dob(get("applicant_dob"))
        if not dob:
            add("age", "Applicant age", False, "Date of birth is required to check the age criteria")
        else:
            age = _age(dob, today)
            lo_a, hi_a = c.get("min_age", 0), c.get("max_age", 200)
            ok = lo_a <= age <= hi_a
            add("age", "Applicant age", ok, f"Age {int(age)} is " + (f"within {lo_a}–{hi_a} years" if ok
                else f"outside the {name} age limit of {lo_a}–{hi_a} years"))
            if c.get("max_age_at_maturity") and months:
                end = age + months / 12
                ok = end <= c["max_age_at_maturity"]
                add("maturity_age", "Age at loan maturity", ok,
                    f"Age at maturity {end:.0f} " + (f"is within the limit of {c['max_age_at_maturity']}" if ok
                    else f"exceeds the limit of {c['max_age_at_maturity']} – reduce the tenure"))

    # ── income / experience / business strength ──
    inc = _num(get("monthly_income"))
    if c.get("min_income") and inc is None:
        add("income", "Monthly income", None, "Monthly income is required")
    if c.get("min_income") and inc is not None:
        ok = inc >= c["min_income"]
        add("income", "Monthly income", ok, f"Monthly income {_money(inc)} " + (f"meets the minimum of {_money(c['min_income'])}" if ok
            else f"is below the minimum of {_money(c['min_income'])} for {name}"))
    if c.get("min_coapp_income"):
        co = _num(get("co_applicant_income"))
        if co is None:
            add("coapp_income", "Co-applicant income", None, "Co-applicant income is required")
        else:
            ok = co >= c["min_coapp_income"]
            add("coapp_income", "Co-applicant income", ok, f"Co-applicant income {_money(co)} " + (
                f"meets the minimum of {_money(c['min_coapp_income'])}" if ok else f"is below the minimum of {_money(c['min_coapp_income'])}"))
    if c.get("min_experience_years") and emp == "salaried":
        exp = _num(get("work_experience"))
        if exp is None:
            add("experience", "Work experience", False, f"Work experience is required (minimum {c['min_experience_years']} year(s))")
        else:
            ok = exp >= c["min_experience_years"]
            add("experience", "Work experience", ok, f"Work experience {exp:g} year(s) " + (
                "meets the minimum" if ok else f"is below the minimum of {c['min_experience_years']} year(s)"))
    if c.get("min_vintage_years"):
        v = _num(get("business_vintage_years"))
        if v is None:
            add("vintage", "Business vintage", None, "Business vintage is required")
        else:
            ok = v >= c["min_vintage_years"]
            add("vintage", "Business vintage", ok, f"Business vintage {v:g} year(s) " + (
                "meets the minimum" if ok else f"is below the minimum of {c['min_vintage_years']} year(s)"))
    if c.get("min_turnover"):
        t = _num(get("annual_turnover"))
        if t is None:
            add("turnover", "Annual turnover", None, "Annual turnover is required")
        else:
            ok = t >= c["min_turnover"]
            add("turnover", "Annual turnover", ok, f"Annual turnover {_money(t)} " + (
                "meets the minimum" if ok else f"is below the minimum of {_money(c['min_turnover'])}"))

    # ── credit score ──
    if c.get("min_cibil"):
        score = _num(get("cibil_score"))
        if score is None:
            add("cibil", "Credit score", None, f"Credit score not available yet (minimum {c['min_cibil']})")
        else:
            ok = score >= c["min_cibil"]
            add("cibil", "Credit score", ok, f"Credit score {score:.0f} " + (f"meets the minimum of {c['min_cibil']}" if ok
                else f"is below the minimum of {c['min_cibil']} for {name}"))

    # ── FOIR (existing EMIs + this EMI) / income ──
    if c.get("max_foir"):
        existing_emis = _num(get("existing_emis"))
        emi = emi_amount(amt, rate, months) if rate is not None and 0 <= rate <= 50 and months and 0 < months <= 360 else None
        if not inc or inc < 0 or emi is None or existing_emis is None:
            add("foir", "EMI-to-income (FOIR)", None, "Income, existing EMIs and proposed loan terms are required (enter 0 if there are no existing EMIs)")
        else:
            foir = (existing_emis + emi) / inc * 100
            ok = foir <= c["max_foir"]
            add("foir", "EMI-to-income (FOIR)", ok, f"FOIR {foir:.0f}% " + (f"is within the limit of {c['max_foir']}%" if ok
                else f"exceeds the limit of {c['max_foir']}% – reduce the amount or extend the tenure"))

    # ── LTV ──
    base_key = p.get("ltv_value_key") or LTV_BASE_KEY.get(key)
    if base_key and amt:
        base = _num(get(base_key))
        limit = c.get("max_ltv")
        for upto, pct in (c.get("ltv_slabs") or []):
            if upto is None or amt <= upto:
                limit = min(limit, pct) if limit is not None and "max_ltv" in (overrides or {}) else pct
                break
        if limit and (base is None or base <= 0):
            add("ltv", "Loan-to-value (LTV)", None, "A positive asset value is required")
        elif limit:
            ltv = amt / base * 100
            ok = ltv <= limit + 0.01
            add("ltv", "Loan-to-value (LTV)", ok, f"LTV {ltv:.0f}% of the {LTV_BASE_NAME.get(base_key, 'asset value')} " + (
                f"is within the {limit}% limit" if ok else f"exceeds the {limit}% limit for this loan amount"))

    # ── vehicle age / allowed values ──
    if c.get("max_vehicle_age_years") and str(get("vehicle_condition") or "").lower() == "used":
        yr = _num(get("vehicle_year"))
        if yr is None:
            add("vehicle_age", "Vehicle age", False, "Manufacturing year is required for a used vehicle")
        else:
            va = today.year - int(yr)
            ok = 0 <= va <= c["max_vehicle_age_years"] and int(yr) == yr
            add("vehicle_age", "Vehicle age", ok, f"Vehicle is {va} year(s) old " + (
                "(within limit)" if ok else f"– maximum {c['max_vehicle_age_years']} years for a used vehicle"))
    for fkey, allowed in (c.get("allowed_values") or {}).items():
        val = get(fkey)
        if val in (None, ""):
            add(f"allowed_{fkey}", fkey, None, f"Enter a value for {fkey.replace('_', ' ')}")
        else:
            ok = str(val).strip().lower() in [a.lower() for a in allowed]
            fl = next((f["label"] for f in product_fields(key) if f["key"] == fkey), fkey)
            add(f"allowed_{fkey}", fl, ok, f"{fl}: {val} " + ("is acceptable" if ok else f"is not accepted – must be one of: {', '.join(allowed)}"))

    # ── selected lender ──
    if lender is not None:
        lname = getattr(lender, "name", "Selected lender")
        if not lender.is_active:
            add("lender_active", "Active lender", False, f"{lname} is inactive")
        if not lender_offers(lender, loan_type):
            add("lender_product", "Lender offers this loan", False, f"{lname} does not offer {name}")
        if amt:
            lo_t, hi_t = getattr(lender, "min_ticket_size", None), getattr(lender, "max_ticket_size", None)
            if (lo_t and amt < lo_t) or (hi_t and amt > hi_t):
                add("lender_ticket", "Lender ticket size", False,
                    f"{lname} lends {_money(lo_t) if lo_t else '—'} – {_money(hi_t) if hi_t else '—'}; requested {_money(amt)}")
        if months:
            lo_m, hi_m = getattr(lender, "min_tenure_months", None), getattr(lender, "max_tenure_months", None)
            if (lo_m and months < lo_m) or (hi_m and months > hi_m):
                add("lender_tenure", "Lender tenure", False, f"{lname} allows {lo_m or '—'}–{hi_m or '—'} months; requested {months:g}")
        r_lo, r_hi = getattr(lender, "interest_rate_min", None), getattr(lender, "interest_rate_max", None)
        if rate is not None and ((r_lo is not None and rate < r_lo) or (r_hi is not None and rate > r_hi)):
            add("lender_rate", "Interest rate", False, f"{lname} offers {r_lo}% – {r_hi}%; entered {rate:g}%")
    return out
