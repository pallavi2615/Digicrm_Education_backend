"""
KYC document OCR + auto-verification.

Flow for one uploaded ID image (PAN / Aadhaar / Voter / DL / Passport):

  1. OCR           image  ──► DigiVerification /api/v7/ocr ──► number, name, DOB ...
  2. Cross-check   OCR fields vs what is typed in the loan application
  3. Verify        PAN     ──► CIBIL bureau pull FIRST (a score proves the PAN exists – and gives you the score)
                           └─ no score / bureau error ──► PAN registry API (fallback)
                   Aadhaar ──► Aadhaar validation
  4. Update        KYCDocument.status = VERIFIED  (otherwise stays PENDING with a reason)

The CIBIL-first order is used when the tenant enabled "CIBIL Report" in Settings → Verification
(that toggle is the tenant's confirmation that applicant consent is collected). With the toggle
off, PAN is verified with the PAN registry only and no bureau report is pulled.

Everything is summarised in a small JSON dict ("ocr summary") that is stored on the OCR
VerificationCheck row and returned to the UI. Full PAN / Aadhaar numbers are NEVER stored
in it – only masked values.
"""

import base64
from io import BytesIO
import logging
import os
from typing import Any, Dict, Iterable, List, Optional

from fastapi import HTTPException
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.models.digiverify import VerificationCheck
from app.models.fintech import CreditCheck, DocStatus, KYCDocument, LoanApplication
from app.models.tenant_setting import VerificationSetting
from app.models.user import User
from app.services import digiverify_service
from app.services.credit_check_service import pull_credit_check
from app.services.fintech_workflow import utc_now
from app.services.ocr_parser import (
    friendly_provider_error, mask_pan, names_match, parse_date, public_fields,
)

logger = logging.getLogger(__name__)

OCR_IMAGE_EXTS = {"jpg", "jpeg", "png"}
NAME_THRESHOLD_STRICT = 0.8      # registry name  vs application name
NAME_THRESHOLD_OCR = 0.6         # OCR'd name (OCR makes spelling mistakes) vs application name


# ───────────────────────────── helpers ─────────────────────────────

def _data_uri(path: str, ext: str) -> str:
    mime = "image/png" if ext == "png" else "image/jpeg"
    with open(path, "rb") as file:
        content = file.read()

    # Phone photos sometimes store rotation in EXIF, which OCR engines may ignore.
    # Keep the original upload and render any EXIF rotation into the OCR copy only.
    try:
        from PIL import Image, ImageOps
    except ImportError:
        return f"data:{mime};base64,{base64.b64encode(content).decode()}"

    try:
        with Image.open(BytesIO(content)) as image:
            if image.width * image.height > 40_000_000:
                raise ValueError("The image is too large to process. Upload a smaller photo of the full document.")
            if image.getexif().get(274, 1) in range(2, 9):
                rotated = ImageOps.exif_transpose(image)
                output = BytesIO()
                if ext == "png":
                    rotated.save(output, format="PNG")
                else:
                    rotated.convert("RGB").save(output, format="JPEG", quality=95)
                content = output.getvalue()
            else:
                image.load()
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError("The file could not be decoded as an image. Upload a readable JPG or PNG.") from exc

    return f"data:{mime};base64,{base64.b64encode(content).decode()}"


def _holder(value: Optional[str]) -> str:
    v = (value or "").strip().lower().replace("-", "_").replace(" ", "_")
    return "co_applicant" if v in ("co_applicant", "coapplicant", "co_app") else "applicant"


def _summary(status: str, message: str, *, holder: str = "applicant", dt: Optional[str] = None,
             fields: Optional[dict] = None, checks: Optional[dict] = None,
             cibil: Optional[dict] = None) -> Dict[str, Any]:
    return {
        "status": status,            # verified | mismatch | unreadable | failed | extracted | skipped | unsupported
        "message": message,
        "holder": holder,
        "doc_type": dt,
        "fields": fields or {},
        "checks": checks or {},
        "cibil": cibil,
        "at": utc_now().isoformat(),
    }


def _dob_match(ocr_iso: Optional[str], loan_dob: Any) -> Optional[bool]:
    a, b = parse_date(ocr_iso), parse_date(loan_dob)
    if not a or not b:
        return None
    return a == b


def _digits(v: Optional[str]) -> str:
    return "".join(ch for ch in (v or "") if ch.isdigit())


def auto_verify_enabled(settings: Optional[VerificationSetting], dt: str) -> bool:
    if not settings:
        return False
    if dt == "pan":
        return bool(settings.auto_verify_pan)
    if dt == "aadhaar":
        return bool(settings.auto_verify_aadhaar)
    return False


# ───────────────────────────── read back ─────────────────────────────

def latest_ocr_for_docs(db: Session, tenant_id: int, doc_ids: Iterable[int]) -> Dict[int, Dict[str, Any]]:
    """{doc_id: latest ocr summary}  – one query for any number of documents."""
    ids = list(doc_ids)
    if not ids:
        return {}
    rows = (
        db.query(VerificationCheck)
        .filter(
            VerificationCheck.tenant_id == tenant_id,
            VerificationCheck.check_type == "ocr",
            VerificationCheck.reference_type == "kyc_doc",
            VerificationCheck.reference_id.in_(ids),
        )
        .order_by(VerificationCheck.id.asc())
        .all()
    )
    out: Dict[int, Dict[str, Any]] = {}
    for r in rows:                                     # later rows overwrite earlier ones
        res = r.result if isinstance(r.result, dict) else {}
        if "status" not in res or "message" not in res:      # raw provider failure, not a summary
            res = _summary(
                "failed",
                res.get("reason") or res.get("message") or r.error_message or "OCR failed",
            )
        out[r.reference_id] = res
    return out


def attach_ocr(db: Session, tenant_id: int, docs: List[KYCDocument]) -> List[KYCDocument]:
    """Sets doc.ocr on each document so response schemas can include it."""
    m = latest_ocr_for_docs(db, tenant_id, [d.id for d in docs])
    for d in docs:
        d.ocr = m.get(d.id)
    return docs


# ───────────────────────────── main entry ─────────────────────────────

def process_document(
    db: Session,
    user: User,
    loan: LoanApplication,
    doc: KYCDocument,
    file_path: str,
    *,
    holder: Optional[str] = None,
    trigger: str = "upload",          # "upload" (respects tenant toggles) | "manual" (user clicked the button)
) -> Dict[str, Any]:
    """Never raises – always returns a summary. Commits its own work."""
    holder = _holder(holder)
    dt = (doc.doc_type or "").strip().lower()
    ext = (doc.file_type or "").strip().lower().lstrip(".")

    if dt not in digiverify_service.OCR_DOC_TYPES:
        return _summary("skipped", "OCR is used for ID documents only (PAN, Aadhaar, Voter ID, Driving Licence, Passport).",
                        holder=holder, dt=dt)

    try:
        settings = db.query(VerificationSetting).filter_by(tenant_id=user.tenant_id).first()
        if trigger == "upload" and not auto_verify_enabled(settings, dt):
            return _persist_outcome(db, user, doc, _summary(
                "skipped",
                "Auto-verification was off for this document type when it was uploaded. "
                "If it is enabled now, select Read & verify for this upload.",
                holder=holder, dt=dt,
            ))

        if ext not in OCR_IMAGE_EXTS:
            return _persist_outcome(db, user, doc, _summary(
                "unsupported", "OCR needs a JPG or PNG photo or scan. Review this file manually.",
                holder=holder, dt=dt,
            ))
        if not file_path or not os.path.isfile(file_path):
            return _persist_failure(db, user, doc, dt, holder, "The stored file is missing. Upload it again.")

        try:
            image = _data_uri(file_path, ext)
        except ValueError as exc:
            return _persist_failure(db, user, doc, dt, holder, str(exc))

        ocr_check = digiverify_service.run_check(
            db, user, check_type="ocr",
            payload={"doc_type": dt, "front": image},
            input_masked=f"{dt}-image",
            reference_type="kyc_doc", reference_id=doc.id,
        )
        if ocr_check.status != "success":
            s = _summary("failed", f"Could not read the document: {friendly_provider_error(ocr_check.error_message, dt)}",
                         holder=holder, dt=dt)
            ocr_check.result = s
            db.commit()
            return s

        parsed = (getattr(ocr_check, "live_data", None) or {}).get("_parsed") or {}
        fields = public_fields(dt, parsed)

        s = _evaluate(db, user, loan, doc, dt, holder, parsed, fields, settings)
        ocr_check.result = s
        db.commit()
        return s

    except HTTPException as e:                      # e.g. wallet balance too low
        db.rollback()
        msg = e.detail if isinstance(e.detail, str) else "Request rejected"
        return _persist_failure(db, user, doc, dt, holder, f"{msg}")
    except Exception as e:
        logger.exception("KYC OCR crashed for doc %s: %s", getattr(doc, "id", "?"), e)
        db.rollback()
        return _persist_failure(db, user, doc, dt, holder, "The verification check could not finish. Try Read & verify again.")


def _persist_failure(db, user, doc, dt, holder, msg) -> Dict[str, Any]:
    return _persist_outcome(db, user, doc, _summary("failed", msg, holder=holder, dt=dt))


def _persist_outcome(db, user, doc, summary: Dict[str, Any]) -> Dict[str, Any]:
    # Preflight outcomes are free and must still survive the application panel reload.
    try:
        db.add(VerificationCheck(
            tenant_id=user.tenant_id, user_id=user.id, check_type="ocr",
            reference_type="kyc_doc", reference_id=doc.id, input_masked=f"{doc.doc_type}-image",
            status=summary["status"], result=summary,
            error_message=summary["message"][:500] if summary["status"] == "failed" else None,
            cost=0, provider="bharat_verify", completed_at=utc_now(),
        ))
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Could not save KYC OCR outcome")
    return summary


def _target(loan: LoanApplication, holder: str) -> Dict[str, Any]:
    if holder == "co_applicant":
        return {"name": loan.co_applicant_name, "pan": loan.co_applicant_pan, "aadhaar": None, "dob": None}
    return {"name": loan.applicant_name, "pan": loan.applicant_pan,
            "aadhaar": loan.applicant_aadhaar, "dob": loan.applicant_dob}


def _evaluate(db, user, loan, doc, dt, holder, parsed, fields, settings) -> Dict[str, Any]:
    t = _target(loan, holder)
    checks: Dict[str, Any] = {"ocr": True}
    kw = dict(holder=holder, dt=dt, fields=fields)

    # name / DOB read from the card vs the application
    name_ocr = names_match(parsed.get("name"), t["name"], NAME_THRESHOLD_OCR)
    dob_ok = _dob_match(parsed.get("dob"), t["dob"])
    checks["name_matches_application"] = name_ocr
    checks["dob_matches_application"] = dob_ok

    if name_ocr is False:
        return _summary("mismatch",
                        f"Name on the document (“{parsed.get('name')}”) does not match the applicant name (“{t['name']}”).",
                        checks=checks, **kw)
    if dob_ok is False:
        return _summary("mismatch", "Date of birth on the document does not match the application.", checks=checks, **kw)

    # ───────────── PAN ─────────────
    if dt == "pan":
        pan = parsed.get("number")
        if not pan:
            return _summary("unreadable",
                            "Could not read a valid PAN number from the image. Upload a clear, full-frame photo or verify manually.",
                            checks=checks, **kw)
        if t["pan"] and t["pan"].strip().upper() != pan:
            checks["number_matches_application"] = False
            return _summary("mismatch",
                            f"PAN on the card ({mask_pan(pan)}) is different from the PAN in the application ({mask_pan(t['pan'].strip().upper())}).",
                            checks=checks, **kw)
        checks["number_matches_application"] = True if t["pan"] else None
        expected_name = t["name"] or parsed.get("name")

        # ── Step A: CIBIL bureau first (applicant only, tenant opted in) ──
        bureau_note = None
        if holder == "applicant" and settings and settings.auto_verify_cibil:
            bureau, bureau_err = _pan_via_bureau(db, user, loan, pan, parsed, t)
            if bureau is not None:
                checks["bureau_pull"] = True
                checks["pan_registry"] = None                    # not needed – bureau already confirmed the PAN
                holder_name = getattr(bureau, "holder_name", None)
                bm = names_match(holder_name, expected_name, NAME_THRESHOLD_STRICT)
                checks["name_matches_bureau_record"] = bm
                cibil = {"score": bureau.cibil_score, "band": bureau.score_band}
                if bm is False:
                    return _summary("mismatch",
                                    f"Name on the bureau record (“{holder_name}”) does not match the applicant name (“{expected_name}”).",
                                    checks=checks, cibil=cibil, **kw)
                _mark_verified(doc)
                _fill_loan(loan, holder, pan=pan, name=holder_name or parsed.get("name"), dob=parsed.get("dob"))
                return _summary("verified",
                                f"PAN read from the image and verified through the CIBIL bureau pull (score {bureau.cibil_score}).",
                                checks=checks, cibil=cibil, **kw)
            checks["bureau_pull"] = False
            bureau_note = f"No CIBIL score ({bureau_err}). "

        # ── Step B: PAN registry (no bureau / no score / bureau error) ──
        reg = digiverify_service.run_check(
            db, user, check_type="pan",
            payload={"pan": pan, "name": parsed.get("name") or t["name"]},
            input_masked=mask_pan(pan), reference_type="kyc_doc", reference_id=doc.id,
        )
        checks["pan_registry"] = reg.status == "success"
        if reg.status != "success":
            return _summary("failed", f"{bureau_note or ''}PAN could not be verified: {friendly_provider_error(reg.error_message, dt)}",
                            checks=checks, cibil={"error": bureau_err} if bureau_note else None, **kw)

        reg_name = (reg.result or {}).get("holder_name")
        reg_match = names_match(reg_name, expected_name, NAME_THRESHOLD_STRICT)
        checks["name_matches_pan_record"] = reg_match
        if reg_match is False:
            return _summary("mismatch",
                            f"Name on the PAN record (“{reg_name}”) does not match the applicant name (“{expected_name}”).",
                            checks=checks, **kw)

        _mark_verified(doc)
        _fill_loan(loan, holder, pan=pan, name=reg_name or parsed.get("name"), dob=parsed.get("dob"))
        return _summary("verified",
                        f"{bureau_note or ''}PAN read from the image and verified with the PAN registry.",
                        checks=checks,
                        cibil={"note": "No CIBIL score yet – pull the credit report manually from the Credit tab."} if bureau_note else None,
                        **kw)

    # ───────────── Aadhaar ─────────────
    if dt == "aadhaar":
        full, last4 = parsed.get("number"), parsed.get("aadhaar_last4")
        if not last4:
            return _summary("unreadable",
                            "Could not read the Aadhaar number from the image. Upload a clear photo of the front side or verify manually.",
                            checks=checks, **kw)
        typed = _digits(t["aadhaar"])
        if typed and typed[-4:] != last4:
            checks["number_matches_application"] = False
            return _summary("mismatch", "Aadhaar number on the card does not match the application.", checks=checks, **kw)
        checks["number_matches_application"] = True if typed else None

        number = full or (typed if len(typed) == 12 else None)
        if not number:
            return _summary("extracted",
                            "Aadhaar number is masked on this card, so it cannot be validated online. Review and verify manually.",
                            checks=checks, **kw)

        reg = digiverify_service.run_check(
            db, user, check_type="aadhaar", payload={"aadhaar": number},
            input_masked=digiverify_service._mask_aadhaar(number),
            reference_type="kyc_doc", reference_id=doc.id,
        )
        checks["aadhaar_validation"] = reg.status == "success"
        if reg.status != "success":
            return _summary("failed", f"Aadhaar could not be verified: {friendly_provider_error(reg.error_message, dt)}",
                            checks=checks, **kw)

        _mark_verified(doc)
        _fill_loan(loan, holder, name=parsed.get("name"), dob=parsed.get("dob"))
        return _summary("verified", "Aadhaar read from the image and validated.", checks=checks, **kw)

    # ───────────── Voter ID / DL / Passport: read only ─────────────
    return _summary("extracted",
                    "Details were read from the document. This ID type has no online check yet — review and verify manually.",
                    checks=checks, **kw)


def _mark_verified(doc: KYCDocument) -> None:
    doc.status = DocStatus.VERIFIED
    doc.verified_at = utc_now()
    doc.rejection_reason = None


def _fill_loan(loan: LoanApplication, holder: str, *, pan: Optional[str] = None,
               name: Optional[str] = None, dob: Optional[str] = None) -> None:
    """Only fills EMPTY application fields – never overwrites what the agent typed."""
    if holder == "co_applicant":
        if pan and not loan.co_applicant_pan:
            loan.co_applicant_pan = pan
        if name and not loan.co_applicant_name:
            loan.co_applicant_name = name
        return
    if pan and not loan.applicant_pan:
        loan.applicant_pan = pan
    if name and not loan.applicant_name:
        loan.applicant_name = name
    if dob and not loan.applicant_dob:
        d = parse_date(dob)
        if d:
            from datetime import datetime as _dt
            loan.applicant_dob = _dt(d.year, d.month, d.day)


def _pan_via_bureau(db: Session, user: User, loan: LoanApplication, pan: str, parsed: Dict[str, Any],
                    t: Dict[str, Any]):
    """CIBIL pull used as the PAN check. Returns (CreditCheck, None) or (None, reason).
    Never raises – any failure just means "fall back to the PAN registry"."""
    # reuse a report already pulled for this loan when it was pulled for the very same PAN
    if t["pan"] and t["pan"].strip().upper() == pan:
        existing = db.query(CreditCheck).filter(
            CreditCheck.loan_id == loan.id, CreditCheck.cibil_score.isnot(None)
        ).order_by(desc(CreditCheck.fetched_at)).first()
        if existing:
            return existing, None
    try:
        check = pull_credit_check(
            db, user, bureau="CIBIL", loan=loan, lead_id=loan.lead_id,
            pan=pan, name=t["name"] or parsed.get("name"), dob=t["dob"], phone=loan.applicant_phone,
        )
        return check, None
    except HTTPException as e:
        reason = e.detail if isinstance(e.detail, str) else "credit check failed"
        return None, friendly_provider_error(reason.replace("Bureau error: ", ""))
    except Exception as e:                 # never fail the document because of the bureau
        logger.exception("Bureau-first PAN check failed: %s", e)
        return None, str(e)
