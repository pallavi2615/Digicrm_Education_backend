"""
Role-based access control utilities.

Provides decorators and helpers to enforce role-based
permissions across API endpoints.
"""

from fastapi import Depends, HTTPException, status
from app.core.deps import get_current_user
from app.core.constants import (
    SUPER_ADMIN_ROLE,
    ADMIN_ROLE,
    MANAGER_ROLE,
    EXECUTIVE_ROLE,
)
from app.models.user import User


# ==========================================
# 1. BASIC ROLE CHECKS
# ==========================================

def require_super_admin(
    user: User = Depends(get_current_user),
) -> User:
    """Dependency that ensures the current user is a SuperAdmin."""
    if user.role != SUPER_ADMIN_ROLE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="SuperAdmin access required",
        )
    return user


def require_role(*allowed_roles: str):
    """Dependency factory that ensures the current user has one of the specified roles."""
    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied. Required roles: {', '.join(allowed_roles)}",
            )
        return user
    return checker


# ==========================================
# 2. FEATURE MATRIX (From the UI Screenshot)
# ==========================================
# Pattern:
#   - super_admin  : full access (view, create, edit, delete)
#   - admin        : full access (view, create, edit, delete)
#   - manager      : NO delete (view, create, edit only)
#   - executive    : NO delete (view, create, edit only)

FEATURE_MATRIX = {
    "dashboard": {
        SUPER_ADMIN_ROLE: ["view", "create", "edit", "delete"],
        ADMIN_ROLE:       ["view", "create", "edit", "delete"],
        MANAGER_ROLE:     ["view", "create", "edit"],
        EXECUTIVE_ROLE:   ["view", "create", "edit"],
    },
    "leads": {
        SUPER_ADMIN_ROLE: ["view", "create", "edit", "delete"],
        ADMIN_ROLE:       ["view", "create", "edit", "delete"],
        MANAGER_ROLE:     ["view", "create", "edit"],
        EXECUTIVE_ROLE:   ["view", "create", "edit"],
    },
    "contacts": {
        SUPER_ADMIN_ROLE: ["view", "create", "edit", "delete"],
        ADMIN_ROLE:       ["view", "create", "edit", "delete"],
        MANAGER_ROLE:     ["view", "create", "edit"],
        EXECUTIVE_ROLE:   ["view", "create", "edit"],
    },
    "companies": {
        SUPER_ADMIN_ROLE: ["view", "create", "edit", "delete"],
        ADMIN_ROLE:       ["view", "create", "edit", "delete"],
        MANAGER_ROLE:     ["view", "create", "edit"],
        EXECUTIVE_ROLE:   ["view", "create", "edit"],
    },
    "pipeline": {
        SUPER_ADMIN_ROLE: ["view", "create", "edit", "delete"],
        ADMIN_ROLE:       ["view", "create", "edit", "delete"],
        MANAGER_ROLE:     ["view", "create", "edit"],
        EXECUTIVE_ROLE:   ["view", "create", "edit"],
    },
    "tasks": {
        SUPER_ADMIN_ROLE: ["view", "create", "edit", "delete"],
        ADMIN_ROLE:       ["view", "create", "edit", "delete"],
        MANAGER_ROLE:     ["view", "create", "edit"],
        EXECUTIVE_ROLE:   ["view", "create", "edit"],
    },
    "calendar": {
        SUPER_ADMIN_ROLE: ["view", "create", "edit", "delete"],
        ADMIN_ROLE:       ["view", "create", "edit", "delete"],
        MANAGER_ROLE:     ["view", "create", "edit"],
        EXECUTIVE_ROLE:   ["view", "create", "edit"],
    },
    "meetings": {
        SUPER_ADMIN_ROLE: ["view", "create", "edit", "delete"],
        ADMIN_ROLE:       ["view", "create", "edit", "delete"],
        MANAGER_ROLE:     ["view", "create", "edit"],
        EXECUTIVE_ROLE:   ["view", "create", "edit"],
    },
    "cashflow": {
        "super_admin":     ["view", "create", "edit", "delete"],
        "admin":           ["view", "create", "edit", "delete"],
        "manager":         ["view"],                    # View only
        "sales_executive": [],                          # No access
    },
    # ── NEW: Payments & Ledger ──────────────────
    "payments": {
        "super_admin":     ["view", "create", "edit", "delete"],
        "admin":           ["view", "create", "edit", "delete"],
        "sales_manager":   ["view"],
        "sales_executive": [],
    },

    # ── NEW: Payout Accounts ────────────────────
    "payout-accounts": {
        "super_admin":     ["view", "create", "edit", "delete"],
        "admin":           ["view", "create", "edit", "delete"],
        "sales_manager":   ["view"],
        "sales_executive": [],
    },

    # ── NEW: Payout History ─────────────────────
    "payout-history": {
        "super_admin":     ["view", "create", "edit", "delete"],
        "admin":           ["view", "create", "edit", "delete"],
        "sales_manager":   ["view"],
        "sales_executive": ["view"],
    },

    # ── NEW: Billing ────────────────────────────
    "billing": {
        "super_admin":     ["view", "create", "edit", "delete"],
        "admin":           ["view", "create", "edit", "delete"],
        "sales_manager":   [],
        "sales_executive": [],
    },

    # ── NEW: Partner Payouts ────────────────────
    "partner": {
        "super_admin":     ["view", "create", "edit", "delete"],
        "admin":           ["view", "create", "edit", "delete"],
        "sales_manager":   ["view"],
        "sales_executive": ["view"],
    },

    # ── NEW: Affiliates ─────────────────────────
    "affiliates": {
        "super_admin":     ["view", "create", "edit", "delete"],
        "admin":           ["view", "create", "edit", "delete"],
        "sales_manager":   ["view"],
        "sales_executive": ["view"],
    },


}


def require_feature_permission(module: str, action: str):
    """
    Enforces the Feature Matrix.
    Example: Depends(require_feature_permission("leads", "delete"))
    """
    def checker(user: User = Depends(get_current_user)) -> User:
        user_role = user.role
        if module not in FEATURE_MATRIX:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Module '{module}' not configured in permissions matrix.",
            )
        allowed = FEATURE_MATRIX[module].get(user_role, [])
        if action not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied: Role '{user_role}' cannot '{action}' in '{module}'.",
            )
        return user
    return checker

# ════════════════════════════════════════════════════════════════════
# MODULE 15 — Reports / Dashboards permissions
# ════════════════════════════════════════════════════════════════════

FEATURE_MATRIX.update({
    "reports": {
        SUPER_ADMIN_ROLE:     ["view", "create", "edit", "delete", "export", "share"],
        ADMIN_ROLE:           ["view", "create", "edit", "delete", "export", "share"],
        MANAGER_ROLE:         ["view", "create", "edit", "export"],
        EXECUTIVE_ROLE:       ["view", "create", "edit", "export"],
        # SALES_MANAGER_ROLE:   ["view", "export"],
        # SALES_EXECUTIVE_ROLE: ["view"],
    },
    "dashboards": {
        SUPER_ADMIN_ROLE:     ["view", "create", "edit", "delete", "share"],
        ADMIN_ROLE:           ["view", "create", "edit", "delete", "share"],
        MANAGER_ROLE:         ["view", "create", "edit"],
        EXECUTIVE_ROLE:       ["view", "create", "edit"],
        # SALES_MANAGER_ROLE:   ["view"],
        # SALES_EXECUTIVE_ROLE: ["view"],
    },
    # Per-format export gates
    "report_exports": {
        SUPER_ADMIN_ROLE:     ["csv", "xlsx", "pdf"],
        ADMIN_ROLE:           ["csv", "xlsx", "pdf"],
        MANAGER_ROLE:         ["csv", "xlsx"],
        EXECUTIVE_ROLE:       ["csv"],
        # SALES_MANAGER_ROLE:   ["csv"],
        # SALES_EXECUTIVE_ROLE: [],
    },
})


def require_report_view():
    """Any role with `view` on reports module."""
    return require_feature_permission("reports", "view")


def require_report_admin():
    """Only super_admin / admin can manage saved reports globally."""
    return require_role(SUPER_ADMIN_ROLE, ADMIN_ROLE)


def require_export_permission(fmt: str):
    """Checks per-format export permission (csv/xlsx/pdf)."""
    return require_feature_permission("report_exports", fmt)


# ════════════════════════════════════════════════════════════════════
# 3. DB-BACKED PERMISSIONS (roles table) — used by the Student modules
# ════════════════════════════════════════════════════════════════════
# The FEATURE_MATRIX above is a fixed, in-code table. The helpers below instead read
# the permission list stored on the user's row in the `roles` table
# (e.g. ["students.read", "student_forms.manage"] or ["*"]), so custom roles work too.

import json
from typing import Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.models.role import Role

# A user who manages the form can also open it and register students, so an admin is not locked
# out just because the role has no explicit students.* permission.
STUDENT_CREATE_PERMS = ("students.create", "student_forms.manage")
STUDENT_READ_PERMS = ("students.read", "students.create", "student_forms.manage")
STUDENT_UPDATE_PERMS = ("students.update", "students.create", "student_forms.manage")
STUDENT_SUBMIT_PERMS = ("students.submit", "students.create", "student_forms.manage")

# Role names that pass the student-management checks even if the roles table has no row /
# permissions for them (what the old hard-coded check in the /student router allowed).
LEGACY_ADMIN_ROLE_NAMES = {"super_admin", "superadmin", "admin", "tenant_admin"}


def _norm_role_name(name: Optional[str]) -> str:
    return (name or "").strip().lower().replace("-", "_").replace(" ", "_")


def has_permission(role_permissions, required: str) -> bool:
    """True if a stored permission list grants `required` ("*", exact match, or "module.*")."""
    if isinstance(role_permissions, str):
        try:
            role_permissions = json.loads(role_permissions)
        except (ValueError, TypeError):
            return False
    if isinstance(role_permissions, dict):  # {"students.read": true, ...}
        role_permissions = [k for k, v in role_permissions.items() if v]
    if not isinstance(role_permissions, list):
        return False
    required = required.replace(":", ".")
    for permission in role_permissions:
        if not isinstance(permission, str):
            continue
        permission = permission.replace(":", ".")
        if permission == "*" or permission == required:
            return True
        if permission.endswith(".*") and required.startswith(permission[:-1]):
            return True
    return False


def get_user_role(user: User, db: Session):
    """The roles-table row for user.role. Case/space-insensitive ("Admin" finds "admin")."""
    name = (user.role or "").strip().lower()
    if not name:
        return None
    return db.query(Role).filter(func.lower(func.trim(Role.name)) == name).first()


def is_global_admin(user: User, db: Session) -> bool:
    if _norm_role_name(user.role) in {"super_admin", "superadmin"}:
        return True
    role = get_user_role(user, db)
    if not role:
        return False
    return _norm_role_name(role.name) in {"super_admin", "superadmin"} or has_permission(role.permissions, "*")


def require_any_permission(*required: str, allow_admin_roles: bool = False):
    """Allow the request when the user's role has at least one of `required`.

    Global admins always pass. With allow_admin_roles=True the legacy admin role names
    (admin / tenant_admin) also pass even when their roles row lacks the permission.
    Example: Depends(require_any_permission(*STUDENT_READ_PERMS))
    """
    def checker(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
        if is_global_admin(user, db):
            return user
        if allow_admin_roles and _norm_role_name(user.role) in LEGACY_ADMIN_ROLE_NAMES:
            return user
        role = get_user_role(user, db)
        if not role:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role not found for user role: {user.role!r}",
            )
        if any(has_permission(role.permissions, r) for r in required):
            return user
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Permission required: {required[0]}",
        )
    return checker


def require_permission(required: str, allow_admin_roles: bool = False):
    """Single-permission shortcut. Example: Depends(require_permission("student_forms.manage"))"""
    return require_any_permission(required, allow_admin_roles=allow_admin_roles)