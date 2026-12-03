# # app/services/fintech_workflow.py
# # All business rules live here so routes stay thin.

# import hashlib
# import os
# import uuid
# from datetime import datetime, timezone
# from typing import Any, Dict, List, Optional, Tuple

# from fastapi import HTTPException
# from sqlalchemy.orm import Session

# from app.models.fintech import (
#     Commission, CommissionStatus, CreditCheck, DocStatus,
#     KYCDocument, LoanApplication, LoanStage, LoanStageHistory,
# )

# # TDS on commission. Rate has changed in recent budgets and depends on the
# # section that applies to your payouts -> keep it configurable & confirm with your CA.
# TDS_PCT = float(os.getenv("COMMISSION_TDS_PCT", "2"))


# def utc_now() -> datetime:
#     """Naive UTC (DB columns are DateTime without tz; mixing aware/naive raises TypeError)."""
#     return datetime.now(timezone.utc).replace(tzinfo=None)


# def new_application_number() -> str:
#     return f"LA{datetime.now().strftime('%y%m%d')}{uuid.uuid4().hex[:6].upper()}"


# # ═════════════════════════ EMI ═════════════════════════
# def calc_emi(principal: Optional[float], annual_rate: Optional[float], months: Optional[int]) -> Optional[float]:
#     if not principal or not months:
#         return None
#     r = (annual_rate or 0) / 12 / 100
#     if r == 0:
#         return round(principal / months, 2)
#     f = (1 + r) ** months
#     return round(principal * r * f / (f - 1), 2)


# # ═════════════════════════ STATE MACHINE ═════════════════════════
# S = LoanStage
# ALLOWED_TRANSITIONS: Dict[LoanStage, set] = {
#     S.DOCS_PENDING:      {S.SUBMITTED_TO_BANK, S.REJECTED},
#     S.SUBMITTED_TO_BANK: {S.UNDER_REVIEW, S.SANCTIONED, S.REJECTED, S.DOCS_PENDING},
#     S.UNDER_REVIEW:      {S.SANCTIONED, S.REJECTED, S.DOCS_PENDING},
#     S.SANCTIONED:        {S.DISBURSED, S.REJECTED},
#     S.DISBURSED:         set(),
#     S.REJECTED:          {S.DOCS_PENDING},       # reopen
# }


# def assert_transition(frm: Optional[LoanStage], to: LoanStage) -> None:
#     frm = frm or S.DOCS_PENDING
#     if to not in ALLOWED_TRANSITIONS.get(frm, set()):
#         allowed = sorted(s.value for s in ALLOWED_TRANSITIONS.get(frm, set()))
#         raise HTTPException(
#             409, f"Cannot move loan from '{frm.value}' to '{to.value}'. Allowed next stages: {allowed}"
#         )


# def record_history(db: Session, loan: LoanApplication, frm: Optional[str], to: str,
#                    user_id: Optional[int], remarks: Optional[str] = None) -> None:
#     db.add(LoanStageHistory(
#         tenant_id=loan.tenant_id, loan_id=loan.id, from_stage=frm, to_stage=to,
#         changed_by=user_id, remarks=remarks,
#     ))


# # ═════════════════════════ DOCUMENT CHECKLIST (dynamic) ═════════════════════════
# ID_PROOFS = [DocType.AADHAAR, DocType.VOTER_ID, DocType.PASSPORT, DocType.DRIVING_LICENSE]
# PROPERTY_KEYWORDS = ("home", "property", "lap", "mortgage", "plot", "construction")


# # def required_doc_groups(loan: LoanApplication) -> List[dict]:
# #     """Each group is satisfied if ANY of its accepted doc types is VERIFIED."""
# #     groups = [
# #         {"label": "PAN card", "types": [DocType.PAN]},
# #         {"label": "Identity / address proof", "types": ID_PROOFS},
# #         {"label": "Photograph", "types": [DocType.PHOTOGRAPH]},
# #     ]
# #     emp = loan.employment_type
# #     emp = getattr(emp, "value", emp)
# #     if emp == "salaried":
# #         groups += [{"label": "Salary slip", "types": [DocType.SALARY_SLIP]},
# #                    {"label": "Bank statement", "types": [DocType.BANK_STATEMENT]}]
# #     elif emp in ("self_employed", "business"):
# #         groups += [{"label": "Income tax return", "types": [DocType.ITR]},
# #                    {"label": "Bank statement", "types": [DocType.BANK_STATEMENT]}]
# #     else:
# #         groups.append({"label": "Bank statement", "types": [DocType.BANK_STATEMENT]})

# #     lt = (loan.loan_type or "").lower()
# #     if any(k in lt for k in PROPERTY_KEYWORDS):
# #         groups.append({"label": "Property documents", "types": [DocType.PROPERTY_DOC, DocType.SALE_DEED]})
# #     return groups


# # ═══════════════════════════════════════════════════════════
# # UK-SPECIFIC DOCUMENT CHECKLIST
# # ═══════════════════════════════════════════════════════════

# def required_doc_groups(loan: LoanApplication) -> List[dict]:
#     """
#     UK-specific required documents, based on:
#     - Loan type (Personal, Home, Business, Buy-to-Let)
#     - Employment type (Salaried, Self-Employed, Business)
#     - Loan stage (initial, review, sanction)
#     """
#     groups = []
    
#     # ═══════════════════════════════════════════════════════════
#     # ALWAYS REQUIRED (Identity + Address)
#     # ═══════════════════════════════════════════════════════════
#     groups += [
#         {
#             "label": "Identity Verification",
#             "category": "identity",
#             "types": [DocType.PASSPORT, DocType.UK_DRIVING_LICENSE, DocType.NATIONAL_ID],
#         },
#         {
#             "label": "Proof of Address",
#             "category": "address",
#             "types": [DocType.UTILITY_BILL, DocType.COUNCIL_TAX_BILL, 
#                       DocType.BANK_STATEMENT_ADDRESS, DocType.TENANCY_AGREEMENT],
#         },
#     ]
    
#     # ═══════════════════════════════════════════════════════════
#     # EMPLOYMENT + INCOME (based on employment type)
#     # ═══════════════════════════════════════════════════════════
#     emp = loan.employment_type
#     emp = getattr(emp, "value", emp)
    
#     if emp == "salaried":
#         groups += [
#             {
#                 "label": "Employment Confirmation",
#                 "category": "employment",
#                 "types": [DocType.EMPLOYMENT_CONTRACT, DocType.EMPLOYMENT_CONFIRMATION, 
#                           DocType.EMPLOYER_DETAILS],
#             },
#             {
#                 "label": "Salary Slips (Last 3 months)",
#                 "category": "income",
#                 "types": [DocType.SALARY_SLIP],
#             },
#             {
#                 "label": "P60 (Last 2 years)",
#                 "category": "income",
#                 "types": [DocType.P60],
#             },
#             {
#                 "label": "Personal Bank Statements (Last 3-6 months)",
#                 "category": "bank",
#                 "types": [DocType.PERSONAL_BANK_STATEMENT],
#             },
#         ]
#     elif emp in ("self_employed", "business"):
#         groups += [
#             {
#                 "label": "SA302 / Tax Year Overview (Last 2 years)",
#                 "category": "self_employed",
#                 "types": [DocType.SA302, DocType.TAX_YEAR_OVERVIEW],
#             },
#             {
#                 "label": "Business Accounts",
#                 "category": "self_employed",
#                 "types": [DocType.BUSINESS_ACCOUNTS],
#             },
#             {
#                 "label": "UTR Details",
#                 "category": "self_employed",
#                 "types": [DocType.UTR_DETAILS],
#             },
#             {
#                 "label": "Business Bank Statements (Last 6 months)",
#                 "category": "bank",
#                 "types": [DocType.BUSINESS_BANK_STATEMENT],
#             },
#         ]
    
#     # ═══════════════════════════════════════════════════════════
#     # CREDIT REPORT (always for UK lending)
#     # ═══════════════════════════════════════════════════════════
#     groups.append({
#         "label": "Credit Report",
#         "category": "credit",
#         "types": [DocType.EXPERIAN_REPORT, DocType.EQUIFAX_REPORT, DocType.TRANSUNION_REPORT],
#     })
    
#     # ═══════════════════════════════════════════════════════════
#     # EXISTING LIABILITIES (if any)
#     # ═══════════════════════════════════════════════════════════
#     if loan.existing_emis and loan.existing_emis > 0:
#         groups.append({
#             "label": "Existing Liabilities",
#             "category": "liabilities",
#             "types": [DocType.EXISTING_LOAN_STATEMENT, DocType.CREDIT_CARD_STATEMENT, 
#                       DocType.MORTGAGE_STATEMENT],
#         })
    
#     # ═══════════════════════════════════════════════════════════
#     # RESIDENTIAL & IMMIGRATION STATUS (if non-UK national)
#     # ═══════════════════════════════════════════════════════════
#     # Check if applicant is on visa (custom_fields)
#     cf = loan.custom_fields or {}
#     if cf.get("is_non_uk_national") or cf.get("visa_required"):
#         groups.append({
#             "label": "Residential & Immigration Status",
#             "category": "immigration",
#             "types": [DocType.VISA, DocType.E_VISA, DocType.SHARE_CODE, 
#                       DocType.RESIDENCY_EVIDENCE],
#         })
    
#     # ═══════════════════════════════════════════════════════════
#     # PROPERTY DOCUMENTS (for Home Loan, LAP, Buy-to-Let)
#     # ═══════════════════════════════════════════════════════════
#     lt = (loan.loan_type or "").lower()
#     if any(k in lt for k in ("home", "property", "lap", "mortgage", "buy-to-let", "btl")):
#         groups += [
#             {
#                 "label": "Property Details",
#                 "category": "property",
#                 "types": [DocType.PROPERTY_DETAILS],
#             },
#             {
#                 "label": "Valuation Report",
#                 "category": "property",
#                 "types": [DocType.VALUATION_REPORT],
#             },
#             {
#                 "label": "Title Register",
#                 "category": "property",
#                 "types": [DocType.TITLE_REGISTER],
#             },
#             {
#                 "label": "Mortgage Offer",
#                 "category": "property",
#                 "types": [DocType.MORTGAGE_OFFER],
#             },
#         ]
    
#     # ═══════════════════════════════════════════════════════════
#     # VEHICLE DOCUMENTS (for Vehicle Loan, Hire Purchase)
#     # ═══════════════════════════════════════════════════════════
#     if any(k in lt for k in ("vehicle", "car", "auto", "hire")):
#         groups += [
#             {
#                 "label": "Vehicle Registration",
#                 "category": "vehicle",
#                 "types": [DocType.VEHICLE_REGISTRATION],
#             },
#             {
#                 "label": "Purchase Invoice",
#                 "category": "vehicle",
#                 "types": [DocType.PURCHASE_INVOICE],
#             },
#             {
#                 "label": "Vehicle Insurance",
#                 "category": "vehicle",
#                 "types": [DocType.VEHICLE_INSURANCE],
#             },
#         ]
    
#     # ═══════════════════════════════════════════════════════════
#     # BUSINESS DOCUMENTS (KYB - for Business Loan)
#     # ═══════════════════════════════════════════════════════════
#     if "business" in lt or emp == "business":
#         groups += [
#             {
#                 "label": "Certificate of Incorporation",
#                 "category": "kyb",
#                 "types": [DocType.CERTIFICATE_OF_INCORPORATION],
#             },
#             {
#                 "label": "Companies House Details",
#                 "category": "kyb",
#                 "types": [DocType.COMPANIES_HOUSE_DETAILS],
#             },
#             {
#                 "label": "VAT Certificate",
#                 "category": "kyb",
#                 "types": [DocType.VAT_CERTIFICATE],
#             },
#             {
#                 "label": "Company Accounts",
#                 "category": "kyb",
#                 "types": [DocType.COMPANY_ACCOUNTS],
#             },
#         ]
    
#     # ═══════════════════════════════════════════════════════════
#     # LOAN APPLICATION DOCUMENTS (always)
#     # ═══════════════════════════════════════════════════════════
#     groups += [
#         {
#             "label": "Loan Application Form",
#             "category": "loan",
#             "types": [DocType.LOAN_APPLICATION_FORM],
#         },
#         {
#             "label": "Loan Purpose Statement",
#             "category": "loan",
#             "types": [DocType.LOAN_PURPOSE],
#         },
#     ]
    
#     return groups

# # def document_checklist(db: Session, loan: LoanApplication) -> List[dict]:
# #     docs = db.query(KYCDocument).filter(
# #         KYCDocument.loan_id == loan.id, KYCDocument.tenant_id == loan.tenant_id
# #     ).all()
# #     out = []
# #     for g in required_doc_groups(loan):
# #         matched = [d for d in docs if d.doc_type in g["types"]]
# #         statuses = {d.status for d in matched}
# #         if DocStatus.VERIFIED in statuses:
# #             st = "verified"
# #         elif DocStatus.PENDING in statuses:
# #             st = "pending"
# #         elif DocStatus.REJECTED in statuses:
# #             st = "rejected"
# #         else:
# #             st = "missing"
# #         out.append({
# #             "label": g["label"],
# #             "accepted_types": [t.value for t in g["types"]],
# #             "status": st,
# #             "doc_ids": [d.id for d in matched],
# #         })
# #     return out

# def document_checklist(db: Session, loan: LoanApplication) -> List[dict]:
#     """
#     Returns list of required documents with their status.
#     Each group has: label, category, types, status, stage_required
#     """
#     docs = db.query(KYCDocument).filter(
#         KYCDocument.loan_id == loan.id, KYCDocument.tenant_id == loan.tenant_id
#     ).all()
    
#     out = []
#     for g in required_doc_groups(loan):
#         matched = [d for d in docs if d.doc_type in g["types"]]
#         statuses = {d.status for d in matched}
        
#         if DocStatus.VERIFIED in statuses:
#             st = "verified"
#         elif DocStatus.PENDING in statuses:
#             st = "pending"
#         elif DocStatus.REJECTED in statuses:
#             st = "rejected"
#         else:
#             st = "missing"
        
#         # ⭐ Stage-wise requirement
#         stage_required_at = "docs_pending"  # Default
#         if g["category"] in ("identity", "address", "employment", "income", "bank"):
#             stage_required_at = "docs_pending"
#         elif g["category"] in ("credit", "liabilities"):
#             stage_required_at = "under_review"
#         elif g["category"] in ("property", "vehicle", "kyb"):
#             stage_required_at = "submitted_to_bank"
#         elif g["category"] == "loan":
#             stage_required_at = "docs_pending"
        
#         out.append({
#             "label": g["label"],
#             "category": g["category"],
#             "accepted_types": [t.value for t in g["types"]],
#             "status": st,
#             "doc_ids": [d.id for d in matched],
#             "stage_required_at": stage_required_at,  # ⭐ NEW
#             "is_blocking": st != "verified",  # ⭐ NEW
#         })
    
#     return out

# REQUIRED_FIELDS = [
#     "loan_type", "loan_amount", "tenure_months", "interest_rate",
#     "applicant_name", "applicant_phone", "applicant_pan", "employment_type", "lender_id",
# ]


# # def submission_readiness(db: Session, loan: LoanApplication) -> dict:
# #     blockers: List[dict] = []

# #     missing = [f for f in REQUIRED_FIELDS if getattr(loan, f) in (None, "")]
# #     if missing:
# #         blockers.append({"type": "missing_fields", "fields": missing,
# #                          "message": f"Complete applicant/loan details: {', '.join(missing)}"})

# #     checklist = document_checklist(db, loan)
# #     not_ok = [c["label"] for c in checklist if c["status"] != "verified"]
# #     if not_ok:
# #         blockers.append({"type": "documents", "items": not_ok,
# #                          "message": f"Documents not verified yet: {', '.join(not_ok)}"})

# #     has_score = loan.cibil_score or db.query(CreditCheck.id).filter(
# #         CreditCheck.loan_id == loan.id, CreditCheck.cibil_score.isnot(None)
# #     ).first()
# #     if not has_score:
# #         blockers.append({"type": "credit_check", "message": "Run a credit bureau check first"})

# #     return {"ready": not blockers, "blockers": blockers, "checklist": checklist}

# def submission_readiness(db: Session, loan: LoanApplication) -> dict:
#     """
#     Check if loan is ready to be submitted.
#     Only checks documents required for 'submitted_to_bank' stage.
#     """
#     blockers = []
    
#     # 1. Check required fields
#     REQUIRED_FIELDS = [
#         "loan_type", "loan_amount", "tenure_months", "interest_rate",
#         "applicant_name", "applicant_phone", "employment_type", "lender_id",
#     ]
#     missing = [f for f in REQUIRED_FIELDS if getattr(loan, f) in (None, "")]
#     if missing:
#         blockers.append({
#             "type": "missing_fields",
#             "fields": missing,
#             "message": f"Complete applicant/loan details: {', '.join(missing)}"
#         })
    
#     # 2. Check documents for submission stage
#     checklist = document_checklist(db, loan)
#     # Only "docs_pending" and "submitted_to_bank" stage docs
#     stage_docs = [c for c in checklist if c["stage_required_at"] in ("docs_pending", "submitted_to_bank")]
#     not_ok = [c["label"] for c in stage_docs if c["status"] != "verified"]
#     if not_ok:
#         blockers.append({
#             "type": "documents",
#             "items": not_ok,
#             "message": f"Documents not verified yet: {', '.join(not_ok)}"
#         })
    
#     # 3. Check credit score
#     has_score = loan.cibil_score or db.query(CreditCheck.id).filter(
#         CreditCheck.loan_id == loan.id, CreditCheck.cibil_score.isnot(None)
#     ).first()
#     if not has_score:
#         blockers.append({
#             "type": "credit_check",
#             "message": "Run a credit bureau check first"
#         })
    
#     return {
#         "ready": not blockers,
#         "blockers": blockers,
#         "checklist": checklist,
#         "required_for_submission": [c["label"] for c in stage_docs],
#     }


# # ═════════════════════════ PAYOUT / COMMISSION ═════════════════════════
# def resolve_payout_pct(lender, amount: Optional[float]) -> float:
#     """Slab format: {"slabs":[{"min":0,"max":5000000,"pct":1.0},{"min":5000000,"max":null,"pct":1.25}]}"""
#     base = lender.payout_percentage or 0
#     slabs = (lender.payout_slab or {}).get("slabs") if isinstance(lender.payout_slab, dict) else None
#     if not slabs or not amount:
#         return base
#     for s in slabs:
#         lo, hi = s.get("min") or 0, s.get("max")
#         if amount >= lo and (hi is None or amount < hi):
#             return float(s.get("pct", base))
#     return base


# def upsert_commission(db: Session, loan: LoanApplication, lender, fallback_agent_id: int) -> Optional[Commission]:
#     if not lender or not loan.disbursed_amount:
#         return None
#     pct = resolve_payout_pct(lender, loan.disbursed_amount)
#     expected = round(loan.disbursed_amount * pct / 100, 2)
#     tds = round(expected * TDS_PCT / 100, 2)
#     net = round(expected - tds, 2)

#     c = db.query(Commission).filter(Commission.loan_id == loan.id).first()
#     if not c:
#         c = Commission(
#             tenant_id=loan.tenant_id, loan_id=loan.id,
#             agent_id=loan.agent_id or fallback_agent_id,
#             status=CommissionStatus.PENDING, received_amount=0,
#         )
#         db.add(c)
#     elif c.status != CommissionStatus.PENDING:
#         return c                      # money already moving -> never silently rewrite
#     c.disbursed_amount = loan.disbursed_amount
#     c.payout_percentage = pct
#     c.expected_amount = expected
#     c.tds_deducted = tds
#     c.net_expected = net
#     return c


# # ═════════════════════════ LEAD  →  APPLICANT ═════════════════════════
# WON_VALUES = {"won", "closed_won", "closed won", "converted", "deal_won"}


# def _first(obj: Any, names: Tuple[str, ...]):
#     for n in names:
#         v = getattr(obj, n, None)
#         if v not in (None, ""):
#             return v
#     return None


# def lead_is_won(lead: Any) -> bool:
#     for attr in ("status", "stage"):
#         v = getattr(lead, attr, None)
#         if v is not None and str(getattr(v, "value", v)).strip().lower() in WON_VALUES:
#             return True
#     return False


# def create_draft_from_lead(db: Session, lead: Any, user_id: int) -> LoanApplication:
#     """Idempotent. Creates a DOCS_PENDING loan file pre-filled from the lead.
#     Does NOT commit – caller commits (so it can run inside the lead-update transaction)."""
#     existing = db.query(LoanApplication).filter(
#         LoanApplication.tenant_id == lead.tenant_id, LoanApplication.lead_id == lead.id
#     ).first()
#     if existing:
#         return existing

#     amount = _first(lead, ("deal_value", "value", "amount", "expected_value", "budget"))
#     owner = _first(lead, ("assigned_to", "owner_id", "agent_id")) or user_id
#     loan = LoanApplication(
#         tenant_id=lead.tenant_id,
#         lead_id=lead.id,
#         contact_id=getattr(lead, "contact_id", None),
#         agent_id=owner,
#         application_number=new_application_number(),
#         applicant_name=_first(lead, ("name", "full_name", "contact_name", "title")),
#         applicant_phone=_first(lead, ("phone", "mobile", "phone_number", "mobile_number")),
#         applicant_email=_first(lead, ("email",)),
#         loan_amount=amount, requested_amount=amount,
#         source="lead", stage=LoanStage.DOCS_PENDING, stage_updated_at=utc_now(),
#     )
#     db.add(loan)
#     db.flush()
#     record_history(db, loan, None, LoanStage.DOCS_PENDING.value, user_id, "Created from won lead")
#     return loan


# def on_lead_won(db: Session, lead: Any, user_id: int) -> Optional[LoanApplication]:
#     """Call this from your lead stage-change route right after the status becomes 'won'."""
#     if lead_is_won(lead):
#         return create_draft_from_lead(db, lead, user_id)
#     return None


# # ═════════════════════════ CREDIT BUREAU ═════════════════════════
# class BureauError(Exception):
#     pass


# def score_band(score: int) -> Tuple[str, str]:
#     if score >= 750: return "Excellent", "Low Risk"
#     if score >= 700: return "Good", "Low-Medium Risk"
#     if score >= 650: return "Fair", "Medium Risk"
#     if score >= 550: return "Poor", "High Risk"
#     return "Very Poor", "Very High Risk"


# class MockBureauProvider:
#     """DEV ONLY – deterministic fake data derived from PAN. Not a real bureau pull."""
#     name = "mock"

#     def fetch(self, *, bureau: str, pan: str, name: Optional[str] = None,
#               dob=None, phone: Optional[str] = None) -> dict:
#         h = int(hashlib.sha256((pan or name or "").upper().encode()).hexdigest(), 16)
#         return {
#             "cibil_score": 550 + h % 351,
#             "enquiries_last_6m": h % 6,
#             "active_loans": (h // 7) % 5,
#             "overdue_amount": 0.0,
#             "report_url": None,
#             "reference": f"MOCK-{uuid.uuid4().hex[:10].upper()}",
#         }


# def get_bureau_provider():
#     """Plug a real provider here (bureau membership / licensed aggregator API) and select via env.
#     Implement a class with the same .fetch(...) signature returning the same dict keys."""
#     kind = os.getenv("BUREAU_PROVIDER", "mock").lower()
#     if kind == "mock":
#         return MockBureauProvider()
#     raise NotImplementedError(f"Bureau provider '{kind}' is not implemented yet")







# # app/services/fintech_workflow.py
# # All business rules live here so routes stay thin.

# import hashlib
# import os
# import uuid
# from datetime import datetime, timezone
# from typing import Any, Dict, List, Optional, Tuple

# from fastapi import HTTPException
# from sqlalchemy.orm import Session

# from app.models.fintech import (
#     Commission, CommissionStatus, CreditCheck, DocStatus,
#     KYCDocument, LoanApplication, LoanStage, LoanStageHistory,
# )

# TDS_PCT = float(os.getenv("COMMISSION_TDS_PCT", "2"))

# def utc_now() -> datetime:
#     return datetime.now(timezone.utc).replace(tzinfo=None)

# def new_application_number() -> str:
#     return f"LA{datetime.now().strftime('%y%m%d')}{uuid.uuid4().hex[:6].upper()}"

# def calc_emi(principal: Optional[float], annual_rate: Optional[float], months: Optional[int]) -> Optional[float]:
#     if not principal or not months:
#         return None
#     r = (annual_rate or 0) / 12 / 100
#     if r == 0:
#         return round(principal / months, 2)
#     f = (1 + r) ** months
#     return round(principal * r * f / (f - 1), 2)

# S = LoanStage
# ALLOWED_TRANSITIONS: Dict[LoanStage, set] = {
#     S.DOCS_PENDING:      {S.SUBMITTED_TO_BANK, S.REJECTED},
#     S.SUBMITTED_TO_BANK: {S.UNDER_REVIEW, S.SANCTIONED, S.REJECTED, S.DOCS_PENDING},
#     S.UNDER_REVIEW:      {S.SANCTIONED, S.REJECTED, S.DOCS_PENDING},
#     S.SANCTIONED:        {S.DISBURSED, S.REJECTED},
#     S.DISBURSED:         set(),
#     S.REJECTED:          {S.DOCS_PENDING},
# }

# def assert_transition(frm: Optional[LoanStage], to: LoanStage) -> None:
#     frm = frm or S.DOCS_PENDING
#     if to not in ALLOWED_TRANSITIONS.get(frm, set()):
#         allowed = sorted(s.value for s in ALLOWED_TRANSITIONS.get(frm, set()))
#         raise HTTPException(
#             409, f"Cannot move loan from '{frm.value}' to '{to.value}'. Allowed next stages: {allowed}"
#         )

# def record_history(db: Session, loan: LoanApplication, frm: Optional[str], to: str,
#                    user_id: Optional[int], remarks: Optional[str] = None) -> None:
#     db.add(LoanStageHistory(
#         tenant_id=loan.tenant_id, loan_id=loan.id, from_stage=frm, to_stage=to,
#         changed_by=user_id, remarks=remarks,
#     ))

# # ═════════════════════════ INDIAN DOCUMENT CHECKLIST ═════════════════════════
# def required_doc_groups(loan: LoanApplication) -> List[dict]:
#     """
#     Indian required documents, based on loan type and employment.
#     """
#     groups = []
    
#     # 1. ALWAYS REQUIRED (Identity + Address)
#     groups += [
#         {
#             "label": "Identity Proof (KYC)",
#             "category": "identity",
#             "types": ["aadhaar", "pan", "voter_id", "passport", "driving_license"],
#         },
#         {
#             "label": "Address Proof",
#             "category": "address",
#             "types": ["utility_bill", "rent_agreement", "bank_statement_address"],
#         },
#     ]
    
#     # 2. EMPLOYMENT + INCOME
#     emp = getattr(loan.employment_type, "value", loan.employment_type)
    
#     if emp == "salaried":
#         groups += [
#             {
#                 "label": "Employment Proof",
#                 "category": "employment",
#                 "types": ["salary_slip", "form_16"],
#             },
#             {
#                 "label": "Bank Statements",
#                 "category": "bank",
#                 "types": ["bank_statement"],
#             },
#         ]
#     elif emp in ("self_employed", "business"):
#         groups += [
#             {
#                 "label": "Income Proof",
#                 "category": "income",
#                 "types": ["itr", "gst_returns"],
#             },
#             {
#                 "label": "Bank Statements",
#                 "category": "bank",
#                 "types": ["bank_statement"],
#             },
#         ]
    
#     # 3. PROPERTY DOCUMENTS
#     lt = (loan.loan_type or "").lower()
#     if any(k in lt for k in ("home", "property", "lap", "mortgage")):
#         groups.append({
#             "label": "Property Documents",
#             "category": "property",
#             "types": ["property_papers", "sale_deed", "noc"],
#         })
    
#     # 4. OTHER
#     groups.append({
#         "label": "Photograph & Signature",
#         "category": "other",
#         "types": ["photograph", "signature"],
#     })
    
#     return groups

# def document_checklist(db: Session, loan: LoanApplication) -> List[dict]:
#     docs = db.query(KYCDocument).filter(
#         KYCDocument.loan_id == loan.id, KYCDocument.tenant_id == loan.tenant_id
#     ).all()
    
#     out = []
#     for g in required_doc_groups(loan):
#         matched = [d for d in docs if d.doc_type in g["types"]]
#         statuses = {d.status for d in matched}
        
#         if DocStatus.VERIFIED in statuses:
#             st = "verified"
#         elif DocStatus.PENDING in statuses:
#             st = "pending"
#         elif DocStatus.REJECTED in statuses:
#             st = "rejected"
#         else:
#             st = "missing"
        
#         stage_required_at = "docs_pending"
        
#         out.append({
#             "label": g["label"],
#             "category": g["category"],
#             "accepted_types": g["types"],
#             "status": st,
#             "doc_ids": [d.id for d in matched],
#             "stage_required_at": stage_required_at,
#             "is_blocking": st != "verified",
#         })
    
#     return out

# def submission_readiness(db: Session, loan: LoanApplication) -> dict:
#     blockers = []
#     REQUIRED_FIELDS = [
#         "loan_type", "loan_amount", "tenure_months", "interest_rate",
#         "applicant_name", "applicant_phone", "employment_type", "lender_id",
#     ]
#     missing = [f for f in REQUIRED_FIELDS if getattr(loan, f) in (None, "")]
#     if missing:
#         blockers.append({
#             "type": "missing_fields",
#             "fields": missing,
#             "message": f"Complete applicant/loan details: {', '.join(missing)}"
#         })
    
#     checklist = document_checklist(db, loan)
#     stage_docs = [c for c in checklist if c["stage_required_at"] in ("docs_pending", "submitted_to_bank")]
#     not_ok = [c["label"] for c in stage_docs if c["status"] != "verified"]
#     if not_ok:
#         blockers.append({
#             "type": "documents",
#             "items": not_ok,
#             "message": f"Documents not verified yet: {', '.join(not_ok)}"
#         })
    
#     has_score = loan.cibil_score or db.query(CreditCheck.id).filter(
#         CreditCheck.loan_id == loan.id, CreditCheck.cibil_score.isnot(None)
#     ).first()
#     if not has_score:
#         blockers.append({
#             "type": "credit_check",
#             "message": "Run a credit bureau check first"
#         })
    
#     return {
#         "ready": not blockers,
#         "blockers": blockers,
#         "checklist": checklist,
#         "required_for_submission": [c["label"] for c in stage_docs],
#     }

# # ═════════════════════════ PAYOUT / COMMISSION ═════════════════════════
# def resolve_payout_pct(lender, amount: Optional[float]) -> float:
#     base = lender.payout_percentage or 0
#     slabs = (lender.payout_slab or {}).get("slabs") if isinstance(lender.payout_slab, dict) else None
#     if not slabs or not amount:
#         return base
#     for s in slabs:
#         lo, hi = s.get("min") or 0, s.get("max")
#         if amount >= lo and (hi is None or amount < hi):
#             return float(s.get("pct", base))
#     return base

# def upsert_commission(db: Session, loan: LoanApplication, lender, fallback_agent_id: int) -> Optional[Commission]:
#     if not lender or not loan.disbursed_amount:
#         return None
#     pct = resolve_payout_pct(lender, loan.disbursed_amount)
#     expected = round(loan.disbursed_amount * pct / 100, 2)
#     tds = round(expected * TDS_PCT / 100, 2)
#     net = round(expected - tds, 2)

#     c = db.query(Commission).filter(Commission.loan_id == loan.id).first()
#     if not c:
#         c = Commission(
#             tenant_id=loan.tenant_id, loan_id=loan.id,
#             agent_id=loan.agent_id or fallback_agent_id,
#             status=CommissionStatus.PENDING, received_amount=0,
#         )
#         db.add(c)
#     elif c.status != CommissionStatus.PENDING:
#         return c
#     c.disbursed_amount = loan.disbursed_amount
#     c.payout_percentage = pct
#     c.expected_amount = expected
#     c.tds_deducted = tds
#     c.net_expected = net
#     return c

# # ═════════════════════════ LEAD  →  APPLICANT ═════════════════════════
# WON_VALUES = {"won", "closed_won", "closed won", "converted", "deal_won"}

# def _first(obj: Any, names: Tuple[str, ...]):
#     for n in names:
#         v = getattr(obj, n, None)
#         if v not in (None, ""):
#             return v
#     return None

# def lead_is_won(lead: Any) -> bool:
#     for attr in ("status", "stage"):
#         v = getattr(lead, attr, None)
#         if v is not None and str(getattr(v, "value", v)).strip().lower() in WON_VALUES:
#             return True
#     return False

# def create_draft_from_lead(db: Session, lead: Any, user_id: int) -> LoanApplication:
#     existing = db.query(LoanApplication).filter(
#         LoanApplication.tenant_id == lead.tenant_id, LoanApplication.lead_id == lead.id
#     ).first()
#     if existing:
#         return existing

#     amount = _first(lead, ("deal_value", "value", "amount", "expected_value", "budget"))
#     owner = _first(lead, ("assigned_to", "owner_id", "agent_id")) or user_id
#     loan = LoanApplication(
#         tenant_id=lead.tenant_id,
#         lead_id=lead.id,
#         contact_id=getattr(lead, "contact_id", None),
#         agent_id=owner,
#         application_number=new_application_number(),
#         applicant_name=_first(lead, ("name", "full_name", "contact_name", "title")),
#         applicant_phone=_first(lead, ("phone", "mobile", "phone_number", "mobile_number")),
#         applicant_email=_first(lead, ("email",)),
#         loan_amount=amount, requested_amount=amount,
#         source="lead", stage=LoanStage.DOCS_PENDING, stage_updated_at=utc_now(),
#     )
#     db.add(loan)
#     db.flush()
#     record_history(db, loan, None, LoanStage.DOCS_PENDING.value, user_id, "Created from won lead")
#     return loan

# def on_lead_won(db: Session, lead: Any, user_id: int) -> Optional[LoanApplication]:
#     if lead_is_won(lead):
#         return create_draft_from_lead(db, lead, user_id)
#     return None

# # ═════════════════════════ CREDIT BUREAU ═════════════════════════
# class BureauError(Exception):
#     pass

# def score_band(score: int) -> Tuple[str, str]:
#     if score >= 750: return "Excellent", "Low Risk"
#     if score >= 700: return "Good", "Low-Medium Risk"
#     if score >= 650: return "Fair", "Medium Risk"
#     if score >= 550: return "Poor", "High Risk"
#     return "Very Poor", "Very High Risk"

# class MockBureauProvider:
#     name = "mock"
#     def fetch(self, *, bureau: str, pan: str, name: Optional[str] = None,
#               dob=None, phone: Optional[str] = None) -> dict:
#         h = int(hashlib.sha256((pan or name or "").upper().encode()).hexdigest(), 16)
#         return {
#             "cibil_score": 550 + h % 351,
#             "enquiries_last_6m": h % 6,
#             "active_loans": (h // 7) % 5,
#             "overdue_amount": 0.0,
#             "report_url": None,
#             "reference": f"MOCK-{uuid.uuid4().hex[:10].upper()}",
#         }

# def get_bureau_provider():
#     kind = os.getenv("BUREAU_PROVIDER", "mock").lower()
#     if kind == "mock":
#         return MockBureauProvider()
#     raise NotImplementedError(f"Bureau provider '{kind}' is not implemented yet")





# app/services/fintech_workflow.py
# All business rules live here so routes stay thin.

import hashlib
import re
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.fintech import (
    Commission, CommissionStatus, CreditCheck, DocStatus,
    KYCDocument, Lender, LoanApplication, LoanStage, LoanStageHistory,
)
from app.models.tenant import Tenant # ⭐ Tenant import kiya
from app.services import loan_products

TDS_PCT = float(os.getenv("COMMISSION_TDS_PCT", "2"))

def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)

def new_application_number() -> str:
    return f"LA{datetime.now().strftime('%y%m%d')}{uuid.uuid4().hex[:6].upper()}"

def calc_emi(principal: Optional[float], annual_rate: Optional[float], months: Optional[int]) -> Optional[float]:
    if not principal or not months:
        return None
    r = (annual_rate or 0) / 12 / 100
    if r == 0:
        return round(principal / months, 2)
    f = (1 + r) ** months
    return round(principal * r * f / (f - 1), 2)

S = LoanStage
ALLOWED_TRANSITIONS: Dict[LoanStage, set] = {
    S.DOCS_PENDING:      {S.SUBMITTED_TO_BANK, S.REJECTED},
    S.SUBMITTED_TO_BANK: {S.UNDER_REVIEW, S.SANCTIONED, S.REJECTED, S.DOCS_PENDING},
    S.UNDER_REVIEW:      {S.SANCTIONED, S.REJECTED, S.DOCS_PENDING},
    S.SANCTIONED:        {S.DISBURSED, S.REJECTED},
    S.DISBURSED:         set(),
    S.REJECTED:          {S.DOCS_PENDING},
}

def assert_transition(frm: Optional[LoanStage], to: LoanStage) -> None:
    frm = frm or S.DOCS_PENDING
    if to not in ALLOWED_TRANSITIONS.get(frm, set()):
        allowed = sorted(s.value for s in ALLOWED_TRANSITIONS.get(frm, set()))
        raise HTTPException(
            409, f"Cannot move loan from '{frm.value}' to '{to.value}'. Allowed next stages: {allowed}"
        )

def record_history(db: Session, loan: LoanApplication, frm: Optional[str], to: str,
                   user_id: Optional[int], remarks: Optional[str] = None) -> None:
    db.add(LoanStageHistory(
        tenant_id=loan.tenant_id, loan_id=loan.id, from_stage=frm, to_stage=to,
        changed_by=user_id, remarks=remarks,
    ))

# ═════════════════════════ DYNAMIC DOCUMENT CHECKLIST (India vs UK) ═════════════════════════
def required_doc_groups(db: Session, loan: LoanApplication) -> List[dict]:
    """
    Tenant ki country (launch_config se) ke hisaab se required documents return karein.
    """
    # 1. Tenant ki details nikaalein
    tenant = db.query(Tenant).filter(Tenant.id == loan.tenant_id).first()
    
    # 2. Default country UK maan lein, agar launch_config mein mile toh wahi use karein
    tenant_country = "IN"
    if tenant and tenant.launch_config:
        step1 = tenant.launch_config.get("step1", {})
        tenant_country = (step1.get("country") or "IN").upper()

    groups = []
    
    # ⭐ Agar Country UK hai
    if tenant_country == "UK":
        groups = [
            {
                "label": "Identity Verification (KYC)",
                "category": "identity",
                "types": ["passport", "uk_driving_license", "national_id"],
            },
            {
                "label": "Proof of Address",
                "category": "address",
                "types": ["utility_bill", "council_tax_bill", "bank_statement_address", "tenancy_agreement"],
            },
            {
                "label": "Personal Information",
                "category": "personal",
                "types": ["date_of_birth_proof", "national_insurance", "address_history"],
            },
            {
                "label": "Employment Details",
                "category": "employment",
                "types": ["employment_contract", "employer_details", "employment_confirmation"],
            },
            {
                "label": "Income Proof",
                "category": "income",
                "types": ["salary_slip", "p60", "pension_statement", "bonus_statement"],
            },
            {
                "label": "Bank Statements",
                "category": "bank",
                "types": ["personal_bank_statement", "business_bank_statement"],
            },
            {
                "label": "Self-Employed Documents",
                "category": "self_employed",
                "types": ["sa302", "tax_year_overview", "business_accounts", "utr_details"],
            },
            {
                "label": "Credit Report",
                "category": "credit",
                "types": ["experian_report", "equifax_report", "transunion_report"],
            },
            {
                "label": "Existing Liabilities",
                "category": "liabilities",
                "types": ["existing_loan_statement", "credit_card_statement", "mortgage_statement"],
            },
            {
                "label": "Residential & Immigration Status",
                "category": "immigration",
                "types": ["visa", "evisa", "share_code", "residency_evidence"],
            },
            {
                "label": "Property Documents",
                "category": "property",
                "types": ["property_details", "valuation_report", "title_register", "mortgage_offer"],
            },
            {
                "label": "Vehicle Documents",
                "category": "vehicle",
                "types": ["vehicle_registration", "purchase_invoice", "vehicle_insurance"],
            },
            {
                "label": "Business Documents (KYB)",
                "category": "kyb",
                "types": ["certificate_of_incorporation", "companies_house_details", "vat_certificate", "company_accounts"],
            },
            {
                "label": "Loan Application Documents",
                "category": "loan",
                "types": ["loan_application_form", "loan_purpose", "loan_offer", "repayment_details"],
            },
        ]
        
    # ⭐ India (default): documents depend on the LOAN TYPE (+ employment type + loan details)
    else:
        groups = loan_products.document_groups(
            loan.loan_type, loan_products.getter_for_loan(loan),
            employment=getattr(getattr(loan, "employment_type", None), "value", getattr(loan, "employment_type", None)),
        )

    return groups

def document_checklist(db: Session, loan: LoanApplication) -> List[dict]:
    docs = db.query(KYCDocument).filter(
        KYCDocument.loan_id == loan.id, KYCDocument.tenant_id == loan.tenant_id
    ).all()

    out = []
    for g in required_doc_groups(db, loan):
        matched = [d for d in docs if d.doc_type in g["types"]]
        statuses = {d.status for d in matched}

        if DocStatus.VERIFIED in statuses:
            st = "verified"
        elif DocStatus.PENDING in statuses:
            st = "pending"
        elif DocStatus.REJECTED in statuses:
            st = "rejected"
        else:
            st = "missing"

        required = g.get("required", True)          # UK groups carry no flag -> required
        out.append({
            "label": g["label"],
            "category": g["category"],
            "accepted_types": g["types"],
            "accepted_documents": g.get("accepted_documents") or loan_products.type_labels(g["types"]),
            "status": st,
            "doc_ids": [d.id for d in matched],
            "stage_required_at": "docs_pending",
            "is_required": required,
            "conditional": g.get("conditional", False),
            "note": g.get("note", ""),
            "is_blocking": required and st != "verified",     # optional documents never block
        })

    return out

CORE_FIELD_LABELS = {
    "loan_type": "Loan type", "loan_amount": "Loan amount", "tenure_months": "Tenure",
    "interest_rate": "Interest rate", "applicant_name": "Applicant name",
    "applicant_phone": "Applicant phone", "lender_id": "Lender",
}


def tenant_criteria_overrides(db: Session, tenant_id: int, key: Optional[str]) -> Optional[dict]:
    """Per-tenant overrides:  tenant.launch_config["loan_criteria"] = {"personal": {"min_income": 20000}}"""
    if not key:
        return None
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    cfg = (getattr(tenant, "launch_config", None) or {}).get("loan_criteria") or {}
    return cfg.get(key)


def loan_criteria_overrides(db: Session, loan: LoanApplication) -> Optional[dict]:
    return tenant_criteria_overrides(db, loan.tenant_id, loan_products.normalize_loan_type(loan.loan_type))


def loan_criteria(db: Session, loan: LoanApplication, *, include_lender: bool = True) -> List[dict]:
    from app.services.lender_directory import lender_policy

    lender = lender_policy(db, loan.tenant_id, loan.lender_id) if include_lender else None
    if not loan_products.normalize_loan_type(loan.loan_type):
        if lender is None:
            return []
        from app.services.lender_directory import matching_issue

        issue = matching_issue(lender, loan.loan_type, loan.loan_amount, loan.tenure_months)
        return [{"id": "lender_match", "label": "Lender eligibility", "ok": False, "message": issue}] if issue else []
    get = loan_products.getter_for_loan(loan)
    score = loan.cibil_score
    if score is None and loan.id is not None:
        latest = db.query(CreditCheck.cibil_score).filter(
            CreditCheck.loan_id == loan.id, CreditCheck.tenant_id == loan.tenant_id,
            CreditCheck.cibil_score.isnot(None),
        ).order_by(CreditCheck.id.desc()).first()
        score = latest.cibil_score if latest else None
    return loan_products.evaluate_criteria(
        loan.loan_type, lambda key: score if key == "cibil_score" else get(key),
        lender=lender, overrides=loan_criteria_overrides(db, loan),
    )


def eligibility_blockers(
    db: Session, loan: LoanApplication, *, include_lender: bool = True, offer_discovery: bool = False,
) -> List[dict]:
    # Banxx returns the price. A rate-dependent check can only run once terms are known.
    awaiting_price = offer_discovery and loan.interest_rate is None
    missing = loan_products.missing_required_fields(loan)
    for field in ("loan_type", "loan_amount", "tenure_months", "interest_rate"):
        if field == "interest_rate" and awaiting_price:
            continue
        if getattr(loan, field) in (None, ""):
            missing.append(field.replace("_", " ").title())
    if awaiting_price and loan.existing_emis is None:
        missing.append("Existing EMIs (enter 0 if none)")
    blockers = [{"type": "missing_fields", "fields": missing,
                 "message": f"Complete application details: {', '.join(missing)}"}] if missing else []
    return blockers + [
        {"type": "eligibility", "rule": rule["id"], "message": rule["message"]}
        for rule in loan_criteria(db, loan, include_lender=include_lender)
        if rule["ok"] is not True and not (awaiting_price and rule["id"] == "foir")
    ]


CORE_FIELD_LABELS = {
    "loan_type": "Loan type", "loan_amount": "Loan amount", "tenure_months": "Tenure",
    "interest_rate": "Interest rate", "applicant_name": "Applicant name",
    "applicant_phone": "Applicant phone", "lender_id": "Lender",
}


def submission_readiness(db: Session, loan: LoanApplication) -> dict:
    blockers = []

    # 1. core fields (every loan type) + the fields THIS loan type needs (property, business, vehicle, ...)
    missing = [CORE_FIELD_LABELS[f] for f in CORE_FIELD_LABELS if getattr(loan, f) in (None, "")]
    if loan_products.normalize_loan_type(loan.loan_type):
        missing += loan_products.missing_required_fields(loan)
    elif not loan.employment_type:                      # unknown / custom loan type: keep the old rule
        missing.append("Employment type")
    if missing:
        blockers.append({
            "type": "missing_fields",
            "fields": missing,
            "message": f"Complete application details: {', '.join(missing)}"
        })

    # 2. ELIGIBILITY – the applicant must meet the criteria of the loan type (age, income, FOIR, LTV, score, lender limits ...)
    criteria = loan_criteria(db, loan)
    for r in criteria:
        if r["ok"] is not True:
            blockers.append({"type": "eligibility", "rule": r["id"], "message": f"Criteria not met: {r['message']}"})

    # 3. documents – only REQUIRED groups block submission
    checklist = document_checklist(db, loan)
    stage_docs = [c for c in checklist
                  if c.get("is_required", True) and c["stage_required_at"] in ("docs_pending", "submitted_to_bank")]
    not_ok = [c["label"] for c in stage_docs if c["status"] != "verified"]
    if not_ok:
        blockers.append({
            "type": "documents",
            "items": not_ok,
            "message": f"Documents not verified yet: {', '.join(not_ok)}"
        })

    # 4. bureau score
    has_score = loan.cibil_score or db.query(CreditCheck.id).filter(
        CreditCheck.loan_id == loan.id, CreditCheck.cibil_score.isnot(None)
    ).first()
    if not has_score:
        blockers.append({
            "type": "credit_check",
            "message": "Run a credit bureau check first"
        })

    return {
        "ready": not blockers,
        "blockers": blockers,
        "checklist": checklist,
        "criteria": criteria,
        "required_for_submission": [c["label"] for c in stage_docs],
    }

# ═════════════════════════ PAYOUT / COMMISSION ═════════════════════════
def resolve_payout_pct(lender, amount: Optional[float]) -> float:
    base = lender.payout_percentage or 0
    slabs = (lender.payout_slab or {}).get("slabs") if isinstance(lender.payout_slab, dict) else None
    if not slabs or not amount:
        return base
    for s in slabs:
        lo, hi = s.get("min") or 0, s.get("max")
        if amount >= lo and (hi is None or amount < hi):
            return float(s.get("pct", base))
    return base

def upsert_commission(db: Session, loan: LoanApplication, lender, fallback_agent_id: int) -> Optional[Commission]:
    if not lender or not loan.disbursed_amount:
        return None
    pct = resolve_payout_pct(lender, loan.disbursed_amount)
    expected = round(loan.disbursed_amount * pct / 100, 2)
    tds = round(expected * TDS_PCT / 100, 2)
    net = round(expected - tds, 2)

    c = db.query(Commission).filter(Commission.loan_id == loan.id).first()
    if not c:
        c = Commission(
            tenant_id=loan.tenant_id, loan_id=loan.id,
            agent_id=loan.agent_id or fallback_agent_id,
            status=CommissionStatus.PENDING, received_amount=0,
        )
        db.add(c)
    elif c.status != CommissionStatus.PENDING:
        return c
    c.disbursed_amount = loan.disbursed_amount
    c.payout_percentage = pct
    c.expected_amount = expected
    c.tds_deducted = tds
    c.net_expected = net
    return c

# ═════════════════════════ LEAD  →  APPLICANT ═════════════════════════
WON_VALUES = {"won", "closed_won", "closed won", "converted", "deal_won"}

def _first(obj: Any, names: Tuple[str, ...]):
    for n in names:
        v = getattr(obj, n, None)
        if v not in (None, ""):
            return v
    return None

def lead_is_won(lead: Any) -> bool:
    for attr in ("status", "stage"):
        v = getattr(lead, attr, None)
        if v is not None and str(getattr(v, "value", v)).strip().lower() in WON_VALUES:
            return True
    return False

def _norm(k: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(k).lower())


# concept -> accepted (normalised) key names. Qualification forms are tenant-customisable, so keys vary:
# "loan_type" / "loanType" / "LoanType" / "Product" all normalise to a known alias.
_CONCEPTS = {
    "loan_type":  ("loantype", "loan", "loanproduct", "product", "producttype", "loancategory", "loanfor", "typeofloan", "loanname", "loanrequirement"),
    "pan":        ("pan", "pannumber", "panno", "pancard", "pancardnumber"),
    "dob":        ("dob", "dateofbirth", "birthdate"),
    "aadhaar":    ("aadhaar", "aadhar", "aadhaarnumber", "aadharnumber", "aadhaarno"),
    "employment": ("employment", "employmenttype", "occupation", "employmentstatus", "professiontype"),
    "income":     ("monthlyincome", "income", "netincome", "monthlysalary", "salary", "netsalary"),
    "amount":     ("loanamount", "amount", "requestedamount", "expectedamount", "amountrequired", "requiredamount", "loanrequired"),
    "tenure":     ("tenure", "tenuremonths", "loantenure", "tenureinmonths"),
    "rate":       ("interestrate", "roi", "rateofinterest"),
    "emi":        ("existingemi", "existingemis", "currentemi"),
    "company":    ("company", "companyname", "employer", "employername", "organisation", "organization", "businessname"),
}


def collect_lead_answers(db: Session, lead: Any) -> dict:
    """normalised-key -> value, from the lead's custom fields AND every qualification submission
    (newest answer wins, older submissions only fill gaps)."""
    merged: dict = {}

    def feed(d):
        if isinstance(d, dict):
            for k, v in d.items():
                if v not in (None, "") and _norm(k) not in merged:
                    merged[_norm(k)] = v

    from app.models.lead_qualification import LeadQualificationForm, LeadQualificationResponse

    rows = db.query(LeadQualificationResponse, LeadQualificationForm).join(
        LeadQualificationForm, LeadQualificationForm.id == LeadQualificationResponse.form_id,
    ).filter(
        LeadQualificationResponse.lead_id == lead.id, LeadQualificationResponse.tenant_id == lead.tenant_id,
    ).order_by(LeadQualificationResponse.submitted_at.desc(), LeadQualificationResponse.id.desc())
    for response, form in rows:
        feed(response.answers)
        feed({field["label"]: response.answers.get(field.get("key"))
              for field in (form.fields or []) if field.get("label")})
    feed(getattr(lead, "custom_fields", None))
    return merged


def _pick(answers: dict, concept: str):
    for a in _CONCEPTS[concept]:
        v = answers.get(a)
        if v not in (None, ""):
            return v
    return None


def _num(v):
    try:
        return float(str(v).replace(",", "").replace("₹", "").strip()) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _to_datetime(v):
    s_ = str(v or "").strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(s_[:10], fmt)
        except ValueError:
            continue
    return None


def _employment_from_text(v) -> Optional[str]:
    t = str(v or "").strip().lower()
    if not t:
        return None
    if "student" in t: return "student"
    if "retire" in t or "pension" in t: return "retired"
    if "self" in t or "professional" in t: return "self_employed"
    if "business" in t or "proprietor" in t or "owner" in t: return "business"
    if "salar" in t or "employee" in t or "service" in t: return "salaried"
    return None


def apply_lead_data(loan: LoanApplication, lead: Any, answers: dict) -> bool:
    """Fill EMPTY loan fields from the lead + qualification answers. Never overwrites what is already there.
    Returns True if anything changed."""
    before = {column.key: getattr(loan, column.key) for column in LoanApplication.__table__.columns}

    if not loan.loan_type:
        raw = _pick(answers, "loan_type") or getattr(lead, "loan_type", None)
        if raw:
            loan.loan_type = loan_products.canonical_label(str(raw))
    if not loan.applicant_pan:
        v = str(_pick(answers, "pan") or "").strip().upper()
        if re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", v):
            loan.applicant_pan = v
    if not loan.applicant_dob:
        d = _to_datetime(_pick(answers, "dob"))
        if d:
            loan.applicant_dob = d
    if not loan.applicant_aadhaar:
        digits = re.sub(r"\D", "", str(_pick(answers, "aadhaar") or ""))
        if len(digits) == 12:
            loan.applicant_aadhaar = "XXXXXXXX" + digits[-4:]     # never store the full number
    if not loan.employment_type:
        e = _employment_from_text(_pick(answers, "employment"))
        if e:
            loan.employment_type = e
    for attr, concept in (("monthly_income", "income"), ("loan_amount", "amount"), ("interest_rate", "rate"), ("existing_emis", "emi")):
        if getattr(loan, attr, None) in (None, ""):
            n_ = _num(_pick(answers, concept))
            if n_ is not None:
                setattr(loan, attr, n_)
                if attr == "loan_amount" and not loan.requested_amount:
                    loan.requested_amount = n_
    if not loan.tenure_months:
        t_ = _num(_pick(answers, "tenure"))
        if t_:
            loan.tenure_months = int(t_)
    if not loan.company_name:
        loan.company_name = _pick(answers, "company") or getattr(lead, "company_name", None)
    for key in ("pincode", "residential_pincode", "office_pincode"):
        value = answers.get(_norm(key))
        if value not in (None, "") and key not in (loan.custom_fields or {}):
            loan.custom_fields = {**(loan.custom_fields or {}), key: value}

    # every other answer that matches a field of THIS loan type's form (by key or by label)
    key = loan_products.normalize_loan_type(loan.loan_type)
    if key:
        for f in loan_products.product_fields(key):
            val = answers.get(_norm(f["key"]))
            if val in (None, ""):
                val = answers.get(_norm(f["label"]))
            if val in (None, "") or f["key"] == "employment_type":
                continue
            conv = _num(val) if f["type"] == "number" else (str(val).strip().lower() in ("true", "yes", "1") if f["type"] == "boolean" else val)
            if f["target"] == "column":
                if getattr(loan, f["key"], None) in (None, ""):
                    setattr(loan, f["key"], conv)
            elif f["key"] not in (loan.custom_fields or {}):
                loan.custom_fields = {**(loan.custom_fields or {}), f["key"]: conv}

    return any(getattr(loan, field) != value for field, value in before.items())


def sync_loan_from_lead(db: Session, loan: LoanApplication, lead: Any) -> bool:
    """Pull (again) whatever the lead / qualification now knows into EMPTY fields of an existing loan."""
    changed = apply_lead_data(loan, lead, collect_lead_answers(db, lead))
    if not (loan.custom_fields or {}).get("_lead_synced"):
        loan.custom_fields = {**(loan.custom_fields or {}), "_lead_synced": True}
        changed = True
    return changed


def create_draft_from_lead(db: Session, lead: Any, user_id: int) -> LoanApplication:
    """Won lead -> loan application. The loan TYPE chosen during lead qualification decides which
    form / documents / lenders / criteria the agent sees next, so the qualification answers
    (loan type, DOB, PAN, employment, income ...) are carried over here."""
    # Serialize draft creation for this lead with the manual from-lead route.
    db.query(type(lead)).filter_by(id=lead.id).with_for_update().one()
    existing = db.query(LoanApplication).filter(
        LoanApplication.tenant_id == lead.tenant_id, LoanApplication.lead_id == lead.id
    ).first()
    if existing:
        return existing

    answers = collect_lead_answers(db, lead)
    amount = loan_products._num(_pick(answers, "amount")) or loan_products._num(_first(
        lead, ("deal_value", "value", "amount", "expected_value", "estimated_value", "budget")
    ))
    amount = amount if amount and amount > 0 else None
    owner = _first(lead, ("assigned_to", "owner_id", "agent_id")) or user_id

    loan = LoanApplication(
        tenant_id=lead.tenant_id,
        lead_id=lead.id,
        contact_id=getattr(lead, "contact_id", None),
        agent_id=owner,
        application_number=new_application_number(),
        applicant_name=_first(lead, ("name", "full_name", "contact_name", "title")),
        applicant_phone=_first(lead, ("phone", "mobile", "phone_number", "mobile_number")),
        applicant_email=_first(lead, ("email",)),
        loan_amount=amount, requested_amount=amount,
        source="lead", stage=LoanStage.DOCS_PENDING, stage_updated_at=utc_now(),
        custom_fields={"_lead_synced": True},
    )
    apply_lead_data(loan, lead, answers)
    if (loan.loan_amount and loan.loan_amount > 0 and loan.interest_rate is not None
            and 0 <= loan.interest_rate <= 50 and loan.tenure_months and 0 < loan.tenure_months <= 360):
        loan.emi_amount = calc_emi(loan.loan_amount, loan.interest_rate, loan.tenure_months)
    db.add(loan)
    db.flush()
    record_history(db, loan, None, LoanStage.DOCS_PENDING.value, user_id, "Created from won lead")
    return loan

def on_lead_won(db: Session, lead: Any, user_id: int) -> Optional[LoanApplication]:
    if lead_is_won(lead):
        return create_draft_from_lead(db, lead, user_id)
    return None

# ═════════════════════════ CREDIT BUREAU ═════════════════════════
class BureauError(Exception):
    pass

def score_band(score: int) -> Tuple[str, str]:
    if score >= 750: return "Excellent", "Low Risk"
    if score >= 700: return "Good", "Low-Medium Risk"
    if score >= 650: return "Fair", "Medium Risk"
    if score >= 550: return "Poor", "High Risk"
    return "Very Poor", "Very High Risk"

class MockBureauProvider:
    name = "mock"
    def fetch(self, *, bureau: str, pan: str, name: Optional[str] = None,
              dob=None, phone: Optional[str] = None) -> dict:
        h = int(hashlib.sha256((pan or name or "").upper().encode()).hexdigest(), 16)
        return {
            "cibil_score": 550 + h % 351,
            "enquiries_last_6m": h % 6,
            "active_loans": (h // 7) % 5,
            "overdue_amount": 0.0,
            "report_url": None,
            "reference": f"MOCK-{uuid.uuid4().hex[:10].upper()}",
        }

class BharatBureauProvider:
    """Real CIBIL pull through DigiVerification  (POST /api/v7/cibil-bureau-report)."""
    name = "bharat"

    def fetch(self, *, bureau: str, pan: str, name: Optional[str] = None,
              dob=None, phone: Optional[str] = None) -> dict:
        from app.services.bharat_verify_client import bharat_verify_client
        from app.services.ocr_parser import find_first

        digits = "".join(ch for ch in (phone or "") if ch.isdigit())[-10:]
        if not pan:
            raise BureauError("PAN is required for a bureau check")
        if not name:
            raise BureauError("Applicant name is required for a bureau check")
        if len(digits) != 10:
            raise BureauError("A valid 10-digit applicant mobile number is required for a bureau check")

        try:
            raw = bharat_verify_client.verify_credit_bureau(pan, name, digits)
        except Exception as e:                      # network / HTTP errors from the client
            raise BureauError(str(e))

        if not isinstance(raw, dict) or raw.get("status") is not True:
            raise BureauError((raw or {}).get("message") or "Credit bureau request failed")

        d = raw.get("data") or {}
        score = find_first(d, ("credit_score", "cibil_score", "score"))
        try:
            score = int(str(score).strip())
        except (TypeError, ValueError):
            raise BureauError("Bureau responded without a credit score")

        def _num(keys, cast):
            v = find_first(d, keys)
            try:
                return cast(str(v).replace(",", "")) if v not in (None, "") else None
            except (TypeError, ValueError):
                return None

        ref = find_first(d, ("reference_id", "request_id", "transaction_id")) or raw.get("request_id")
        holder = find_first(d, ("consumer_name", "applicant_name", "full_name", "fullname", "holder_name"))
        return {
            "holder_name": str(holder).strip() if holder else None,
            "cibil_score": score,
            "enquiries_last_6m": _num(("enquiries_last_6m", "enquiry_count", "enquiries"), int),
            "active_loans": _num(("active_loans", "active_accounts", "total_active_accounts"), int),
            "overdue_amount": _num(("overdue_amount", "total_overdue", "overdue"), float),
            "report_url": find_first(d, ("report_url", "pdf_url", "report_link")),
            "reference": str(ref)[:100] if ref else None,
        }


def get_bureau_provider():
    """
    BUREAU_PROVIDER=bharat -> real CIBIL pull
    BUREAU_PROVIDER=mock   -> fake deterministic score (dev only)
    Not set: real provider when the DigiVerification secret is configured, otherwise mock.
    """
    kind = os.getenv("BUREAU_PROVIDER", "").lower()
    if not kind:
        from app.core.config import settings
        kind = "bharat" if getattr(settings, "BHARAT_VERIFY_SECRET_KEY", "") else "mock"
    if kind == "mock":
        return MockBureauProvider()
    if kind in ("bharat", "digiverify", "digiverification"):
        return BharatBureauProvider()
    raise NotImplementedError(f"Bureau provider '{kind}' is not implemented yet")
