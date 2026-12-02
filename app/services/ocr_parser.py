"""
OCR response parsing + matching helpers (pure functions, no DB / no network).

The DigiVerification /api/v7/ocr response layout is not fixed for us, so the
parser is deliberately tolerant:

  1. it looks for well-known key names anywhere in the (nested) response, and
  2. if a key is missing it falls back to regex over ALL text values
     (PAN = AAAAA9999A, Aadhaar = 12 digits, DOB = dd/mm/yyyy ...).

So even if the provider renames a field, the PAN / Aadhaar number is still found.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from difflib import SequenceMatcher
from typing import Any, Dict, Iterable, List, Optional, Tuple

PAN_RE = re.compile(r"\b([A-Z]{5}[0-9]{4}[A-Z])\b")
AADHAAR_FULL_RE = re.compile(r"(?<!\d)(\d{4})[\s\-]?(\d{4})[\s\-]?(\d{4})(?!\d)")
AADHAAR_MASKED_RE = re.compile(r"[Xx*•]{4}[\s\-]?[Xx*•]{4}[\s\-]?(\d{4})(?!\d)")
DOB_RE = re.compile(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})\b|\b(\d{4})[/\-.](\d{1,2})[/\-.](\d{1,2})\b")

NAME_KEYS = ("name", "fullname", "full_name", "holder_name", "card_holder_name", "cardholder_name", "person_name")
FATHER_KEYS = ("father_name", "fathers_name", "father", "guardian_name", "care_of", "relative_name")
DOB_KEYS = ("dob", "date_of_birth", "birth_date", "dateofbirth", "year_of_birth")
GENDER_KEYS = ("gender", "sex")
ADDRESS_KEYS = ("address", "full_address", "permanent_address")
PAN_KEYS = ("pan_number", "pan", "pan_no", "panno", "id_number", "document_number", "number")
AADHAAR_KEYS = ("aadhaar_number", "aadhar_number", "aadhaar", "aadhar", "uid", "id_number", "document_number", "number")
VOTER_KEYS = ("epic_number", "voter_id", "voter_id_number", "id_number", "document_number", "number")
DL_KEYS = ("dl_number", "license_number", "licence_number", "driving_license_number", "id_number", "document_number", "number")
PASSPORT_KEYS = ("passport_number", "passport_no", "file_number", "id_number", "document_number", "number")


# ─────────────────────────── generic helpers ───────────────────────────

def flatten(obj: Any, prefix: str = "") -> Dict[str, Any]:
    """{'a': {'b': 1}, 'c': [{'d': 2}]} -> {'a.b': 1, 'c.0.d': 2}"""
    out: Dict[str, Any] = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.update(flatten(v, f"{prefix}{k}." if prefix is not None else f"{k}."))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out.update(flatten(v, f"{prefix}{i}."))
    else:
        out[prefix[:-1] if prefix.endswith(".") else prefix] = obj
    return out


def _norm_key(k: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(k).lower())


def find_first(obj: Any, keys: Iterable[str]) -> Optional[Any]:
    """First non-empty scalar value whose (leaf) key matches one of `keys`, searched in priority order."""
    flat = flatten(obj, "")
    leaf: List[Tuple[str, Any]] = []
    for path, val in flat.items():
        if val in (None, "", [], {}):
            continue
        leaf.append((_norm_key(path.split(".")[-1]), val))
    for wanted in keys:
        w = _norm_key(wanted)
        for k, v in leaf:
            if k == w and isinstance(v, (str, int, float)):
                return v
    return None


def _all_text(obj: Any) -> str:
    return " \n ".join(str(v) for v in flatten(obj, "").values() if isinstance(v, (str, int)) and str(v).strip())


def mask_pan(pan: str) -> str:
    return f"{pan[:5]}****{pan[-1]}" if pan and len(pan) >= 10 else (pan or "")


def mask_aadhaar_last4(last4: str) -> str:
    return f"XXXX-XXXX-{last4}" if last4 else ""


def parse_date(value: Any) -> Optional[date]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip()
    if "T" in s:
        s = s.split("T")[0]
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%Y/%m/%d", "%d/%m/%y", "%d-%b-%Y", "%d %b %Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    m = DOB_RE.search(s)
    if m:
        try:
            if m.group(1):
                return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            return date(int(m.group(4)), int(m.group(5)), int(m.group(6)))
        except ValueError:
            return None
    return None


# ─────────────────────────── name matching ───────────────────────────

_TITLES = {"mr", "mrs", "ms", "miss", "shri", "smt", "sri", "kumari", "dr", "late"}


def _tokens(name: str) -> List[str]:
    toks = re.sub(r"[^a-z\s]", " ", (name or "").lower()).split()
    return [t for t in toks if t not in _TITLES]


def name_similarity(a: Optional[str], b: Optional[str]) -> Optional[float]:
    """0..1 similarity, None when either side is empty. Order-insensitive, tolerant of initials."""
    ta, tb = _tokens(a or ""), _tokens(b or "")
    if not ta or not tb:
        return None
    # initials: "R Kumar" vs "Rahul Kumar"
    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    used = [False] * len(long_)
    hit = 0
    for t in short:
        for i, u in enumerate(long_):
            if used[i]:
                continue
            if t == u or (len(t) == 1 and u.startswith(t)) or (len(u) == 1 and t.startswith(u)):
                used[i] = True
                hit += 1
                break
    containment = hit / len(short)
    seq = SequenceMatcher(None, " ".join(sorted(ta)), " ".join(sorted(tb))).ratio()
    if containment == 1:
        # every word of the shorter name is in the longer one (middle name / initials missing)
        contain_score = 0.95 if len(short) >= 2 else 0.7
    else:
        contain_score = containment * 0.8
    return max(contain_score, seq)


def names_match(a: Optional[str], b: Optional[str], threshold: float = 0.8) -> Optional[bool]:
    sim = name_similarity(a, b)
    return None if sim is None else sim >= threshold


# ─────────────────────────── main parser ───────────────────────────

def parse_ocr(doc_type: str, data: Any) -> Dict[str, Any]:
    """
    Normalise whatever the OCR API returned into:
      {number, number_kind, aadhaar_last4, name, father_name, dob, gender, address, keys}
    `number` is the FULL id number (kept in memory only – never persist it for Aadhaar).
    """
    dt = (doc_type or "").lower()
    data = data if data is not None else {}
    text = _all_text(data)

    out: Dict[str, Any] = {
        "number": None, "number_kind": None, "aadhaar_last4": None,
        "name": None, "father_name": None, "dob": None, "gender": None, "address": None,
        "keys": sorted({k.split(".")[-1] for k in flatten(data, "").keys() if k})[:40],
    }

    name = find_first(data, NAME_KEYS)
    out["name"] = re.sub(r"\s+", " ", str(name)).strip() if name else None
    father = find_first(data, FATHER_KEYS)
    out["father_name"] = re.sub(r"\s+", " ", str(father)).strip() if father else None
    gender = find_first(data, GENDER_KEYS)
    out["gender"] = str(gender).strip() if gender else None
    addr = find_first(data, ADDRESS_KEYS)
    out["address"] = str(addr).strip() if addr else None

    dob_raw = find_first(data, DOB_KEYS)
    dob = parse_date(dob_raw) if dob_raw else None
    if not dob:
        m = DOB_RE.search(text)
        dob = parse_date(m.group(0)) if m else None
    out["dob"] = dob.isoformat() if dob else None

    if dt == "pan":
        cand = find_first(data, PAN_KEYS)
        pan = None
        if cand:
            m = PAN_RE.search(str(cand).upper().replace(" ", ""))
            pan = m.group(1) if m else None
        if not pan:
            m = PAN_RE.search(text.upper())
            pan = m.group(1) if m else None
        out["number"], out["number_kind"] = pan, "pan"

    elif dt == "aadhaar":
        full = None
        cand = find_first(data, AADHAAR_KEYS)
        for source in ([str(cand)] if cand else []) + [text]:
            m = AADHAAR_FULL_RE.search(source)
            if m:
                full = "".join(m.groups())
                break
        if full:
            out["number"], out["aadhaar_last4"] = full, full[-4:]
        else:
            m = AADHAAR_MASKED_RE.search(text)
            if m:
                out["aadhaar_last4"] = m.group(1)
        out["number_kind"] = "aadhaar"

    else:
        keys = {"voter_id": VOTER_KEYS, "driving_license": DL_KEYS, "passport": PASSPORT_KEYS}.get(dt, ("id_number",))
        cand = find_first(data, keys)
        out["number"] = str(cand).strip().upper() if cand else None
        out["number_kind"] = dt

    return out


def public_fields(doc_type: str, parsed: Dict[str, Any]) -> Dict[str, Any]:
    """What is safe to store / show: masked numbers only."""
    dt = (doc_type or "").lower()
    if dt == "pan":
        num = mask_pan(parsed.get("number") or "")
    elif dt == "aadhaar":
        num = mask_aadhaar_last4(parsed.get("aadhaar_last4") or "")
    else:
        n = parsed.get("number") or ""
        num = f"{n[:2]}****{n[-3:]}" if len(n) > 6 else n
    return {k: v for k, v in {
        "number": num or None,
        "name": parsed.get("name"),
        "father_name": parsed.get("father_name"),
        "dob": parsed.get("dob"),
        "gender": parsed.get("gender"),
    }.items() if v}


def friendly_provider_error(msg: Optional[str], doc_type: Optional[str] = None) -> str:
    """Turn raw DigiVerification errors into something an agent can act on."""
    m = (msg or "").strip()
    low = m.lower()
    if "iwb001" in low or "insufficient wallet" in low:
        return ("The DigiVerification provider wallet has insufficient balance. "
                "Recharge it in your DigiVerification dashboard and retry (nothing was charged here).")
    if "not detected" in low or "document not" in low or "could not detect" in low:
        what = {"pan": "PAN card", "aadhaar": "Aadhaar card"}.get((doc_type or "").lower(), "document")
        return (f"OCR ran, but the provider could not identify the {what}. "
                "Try the original, upright image of the full front side, then use Read & verify.")
    if "validation failed" in low and "doc_back_image" in low:
        return "The provider requires a back image for this document type."
    return m or "Verification failed"
