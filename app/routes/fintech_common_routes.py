# app/api/v1/fintech/common.py
import os
import uuid
from typing import Optional

from fastapi import HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.models.fintech import Lender, LoanApplication
from app.models.tenant import Tenant
from app.models.user import User

# ── agent visibility ─────────────────────────────────────────
# Users whose role is NOT in this set only see loans where agent_id == their id.
# If your User model has no `role` attribute, everybody is treated as privileged.
PRIVILEGED_ROLES = {"admin", "super_admin", "superadmin", "owner", "manager", "tenant_admin"}


def is_privileged(user: User) -> bool:
    if not hasattr(user, "role"):
        return True
    if getattr(user, "is_superuser", False):
        return True
    role = getattr(user, "role", None)
    return str(getattr(role, "value", role) or "").lower() in PRIVILEGED_ROLES


def scope_loans(q, user: User):
    return q if is_privileged(user) else q.filter(LoanApplication.agent_id == user.id)


# ── module / feature access ──────────────────────────────────
def _tenant(db: Session, user: User) -> Tenant:
    tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()
    if not tenant:
        raise HTTPException(404, "Tenant not found")
    return tenant


def check_module_access(db: Session, user: User, module_key: str) -> None:
    if module_key not in (_tenant(db, user).enabled_modules or []):
        raise HTTPException(403, f"Module '{module_key}' not enabled for this tenant")


def check_feature_access(db: Session, user: User, module_key: str, feature_key: str) -> None:
    # ADMIN BYPASS: Agar user privileged hai (Admin/Manager), toh usko sab allow karo
    if is_privileged(user):
        return
        
    # Normal users ke liye feature check
    feats = (_tenant(db, user).enabled_features or {}).get(module_key, [])
    if feature_key not in feats:
        raise HTTPException(403, f"Feature '{feature_key}' not enabled in module '{module_key}'")

# ── tenant-safe lookups ──────────────────────────────────────
def get_tenant_loan_or_404(db: Session, loan_id: int, user: User, *, for_update: bool = False) -> LoanApplication:
    query = scope_loans(db.query(LoanApplication).filter_by(id=loan_id, tenant_id=user.tenant_id), user)
    if for_update:
        query = query.with_for_update()
    loan = query.first()
    if not loan:
        raise HTTPException(404, "Loan application not found")
    return loan


def get_tenant_lender_or_404(db: Session, lender_id: int, tenant_id: int) -> Lender:
    lender = db.query(Lender).filter(Lender.id == lender_id, Lender.tenant_id == tenant_id).first()
    if not lender:
        raise HTTPException(404, "Lender not found")
    return lender


def get_tenant_lead_or_404(db: Session, lead_id: int, tenant_id: int):
    from app.models.lead import Lead      # ← adjust import path to your Lead model
    lead = db.query(Lead).filter(Lead.id == lead_id, Lead.tenant_id == tenant_id).first()
    if not lead:
        raise HTTPException(404, "Lead not found")
    return lead


def validate_refs(db: Session, user: User, data: dict) -> None:
    """Make sure lender / lead ids belong to the same tenant (no cross-tenant linking)."""
    if data.get("lender_id"):
        lender = get_tenant_lender_or_404(db, data["lender_id"], user.tenant_id)
        if not lender.is_active:
            raise HTTPException(400, "Selected lender is inactive")
    if data.get("lead_id"):
        get_tenant_lead_or_404(db, data["lead_id"], user.tenant_id)


# ── secure file storage (served ONLY via authenticated download endpoints) ──
UPLOAD_ROOT = os.getenv("FINTECH_UPLOAD_DIR", "uploads")
ALLOWED_EXTENSIONS = {"pdf", "jpg", "jpeg", "png", "doc", "docx"}
MAX_FILE_SIZE = 10 * 1024 * 1024
MAGIC = {
    "pdf": (b"%PDF",), "jpg": (b"\xff\xd8\xff",), "jpeg": (b"\xff\xd8\xff",),
    "png": (b"\x89PNG",), "docx": (b"PK",), "doc": (b"\xd0\xcf\x11\xe0",),
}


def stored_path(subdir: str, name: str) -> str:
    return os.path.join(UPLOAD_ROOT, subdir, os.path.basename(name))   # basename → no path traversal


async def save_upload(file: UploadFile, subdir: str):
    name = file.filename or ""
    if "." not in name:
        raise HTTPException(400, "Invalid file name")
    ext = name.rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, f"File type .{ext} not allowed")

    os.makedirs(os.path.join(UPLOAD_ROOT, subdir), exist_ok=True)
    unique = f"{uuid.uuid4().hex}.{ext}"
    path = stored_path(subdir, unique)
    size, first = 0, True
    try:
        with open(path, "wb") as out:
            while chunk := await file.read(1024 * 1024):
                if first:
                    if not chunk.startswith(MAGIC[ext]):
                        raise HTTPException(400, "File content does not match its extension")
                    first = False
                size += len(chunk)
                if size > MAX_FILE_SIZE:
                    raise HTTPException(413, "File too large (max 10MB)")
                out.write(chunk)
        if size == 0:
            raise HTTPException(400, "Empty file")
    except Exception:
        if os.path.exists(path):
            os.remove(path)
        raise
    return unique, size, ext