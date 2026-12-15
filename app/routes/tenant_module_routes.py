
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.db.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.models.tenant import Tenant
from app.models.role import Role
from app.models.master import ModuleMaster


router = APIRouter(prefix="/tenants", tags=["Tenant Modules"])


# =========================================================
# CATEGORIES
# =========================================================

CATEGORY_ICONS = {
    "core": "Layers",
    "sales": "KanbanSquare",
    "fintech": "Landmark",
    "education": "GraduationCap",
    "marketing": "Megaphone",
    "support": "Headphones",
    "ops": "Zap",
    "analytics": "BarChart3",
    "system": "Settings",
    "admin": "Crown",
}

CATEGORY_ORDER = [
    "core",
    "sales",
    "fintech",
    "education",
    "marketing",
    "support",
    "ops",
    "analytics",
    "system",
    "admin",
]

TENANT_HIDDEN_CATEGORIES = {"fintech"}
TENANT_HIDDEN_KEYS = {"industry_workspace"}


# =========================================================
# REQUEST SCHEMAS
# =========================================================

class ActivateModulesPayload(BaseModel):
    modules: List[str] = Field(..., min_length=1)


class DeactivateModulesPayload(BaseModel):
    modules: List[str] = Field(..., min_length=1)


class ModuleOrderPayload(BaseModel):
    order: Dict[str, int]


class AddModulePayload(BaseModel):
    key: str = Field(..., min_length=2, max_length=50)
    name: str = Field(..., min_length=2, max_length=100)
    description: Optional[str] = None
    icon: Optional[str] = "Circle"
    category: Optional[str] = "core"

    is_core: bool = False
    default_enabled: bool = False
    is_active: bool = True
    is_always_on: bool = False

    dependencies: List[str] = Field(default_factory=list)

    sort_order: int = 0
    parent_key: Optional[str] = None
    url_path: Optional[str] = None
    role: Optional[str] = Field(default=None, min_length=2, max_length=100)


class UpdateModulePayload(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    icon: Optional[str] = None
    category: Optional[str] = None
    is_core: Optional[bool] = None
    default_enabled: Optional[bool] = None
    is_active: Optional[bool] = None
    is_always_on: Optional[bool] = None
    dependencies: Optional[List[str]] = None
    sort_order: Optional[int] = None
    parent_key: Optional[str] = None
    url_path: Optional[str] = None


class RoleModuleAssignmentPayload(BaseModel):
    role: str = Field(..., min_length=2, max_length=100)
    modules: List[str] = Field(default_factory=list)


# =========================================================
# COMMON HELPERS
# =========================================================

def get_current_tenant(db: Session, user: User):
    if not user.tenant_id:
        raise HTTPException(
            status_code=400,
            detail="User is not associated with a tenant"
        )

    tenant = db.query(Tenant).filter(
        Tenant.id == user.tenant_id
    ).first()

    if not tenant:
        raise HTTPException(
            status_code=404,
            detail="Tenant not found"
        )

    return tenant


def require_platform_admin(user: User):
    if user.role == "super_admin":
        return

    if user.role == "admin" and user.tenant_id == 1:
        return

    raise HTTPException(
        status_code=403,
        detail="Only platform admin can manage global modules"
    )


def is_platform_user(user: User) -> bool:
    return (
        user.role == "super_admin"
        or (user.role == "admin" and user.tenant_id == 1)
    )


def is_tenant_hidden(module: ModuleMaster) -> bool:
    return (
        (module.category or "").strip().lower()
        in TENANT_HIDDEN_CATEGORIES
        or module.key in TENANT_HIDDEN_KEYS
    )


def get_tenant_order(tenant: Tenant) -> Dict[str, int]:
    return dict(getattr(tenant, "module_order", None) or {})


def serialize_module(module: ModuleMaster):
    return {
        "id": module.id,
        "key": module.key,
        "name": module.name,
        "description": module.description,
        "icon": module.icon,
        "category": module.category,
        "is_core": module.is_core,
        "default_enabled": module.default_enabled,
        "is_active": module.is_active,
        "is_always_on": module.is_always_on,
        "dependencies": module.dependencies or [],
        "sort_order": module.sort_order,
        "parent_key": module.parent_key,
        "url_path": module.url_path,
    }


def normalize_role_name(role_name: str) -> str:
    return (
        (role_name or "")
        .strip()
        .lower()
        .replace(" ", "_")
        .replace("-", "_")
    )


def require_tenant_admin(user: User):
    if user.role not in ("admin", "super_admin"):
        raise HTTPException(
            status_code=403,
            detail="Only tenant admins can manage role modules"
        )


def tenant_roles_query(db: Session, tenant: Tenant):
    return db.query(Role)


def get_assignable_role(db: Session, role_name: str):
    role_key = normalize_role_name(role_name)

    if not role_key:
        raise HTTPException(
            status_code=400,
            detail="Role name is required"
        )

    roles = db.query(Role).all()

    for role in roles:
        if normalize_role_name(role.name) == role_key:
            return {
                "id": role.id,
                "name": normalize_role_name(role.name),
                "label": role.label or role.name,
                "is_custom": True,
            }

    raise HTTPException(
        status_code=404,
        detail=f"Role '{role_name}' not found in database"
    )


# =========================================================
# ROLE PERMISSIONS + MODULE ASSIGNMENT STORAGE
# =========================================================
#
# IMPORTANT:
# Role.permissions is an existing JSON array.
#
# Existing examples:
# ["*"]
# ["dashboard", "leads", "contacts"]
# ["dashboard:create", "dashboard:view"]
#
# We will continue using this same array.
#
# Module keys are identified by matching exact values against
# ModuleMaster.key.
#
# Permission strings such as dashboard:create are preserved.
# They are NOT treated as module keys.
# =========================================================

def get_all_module_keys(db: Session) -> set:
    rows = db.query(ModuleMaster.key).all()

    return {
        str(row[0]).strip()
        for row in rows
        if row[0] and str(row[0]).strip()
    }


def get_role_permission_values(role: Role) -> List[str]:
    permissions = role.permissions or []

    if isinstance(permissions, list):
        return [
            str(item).strip()
            for item in permissions
            if isinstance(item, str) and item.strip()
        ]

    # Backward compatibility if any old record uses a dictionary.
    if isinstance(permissions, dict):
        values = []

        for key, value in permissions.items():
            if key.startswith("_"):
                continue

            if value:
                values.append(str(key).strip())

        return values

    return []


def get_global_role_module_keys(
    role: Role,
    db: Session
) -> List[str]:
    """
    Read only actual ModuleMaster keys from Role.permissions.

    Permission actions such as dashboard:create remain separate
    and are not returned as module assignments.
    """
    permission_values = get_role_permission_values(role)
    known_module_keys = get_all_module_keys(db)

    assigned = {
        value
        for value in permission_values
        if value in known_module_keys
    }

    return sorted(assigned)


def set_global_role_module_keys(
    role: Role,
    module_keys: set,
    db: Session
) -> List[str]:
    """
    Update module assignments without overwriting permissions.

    Existing permission strings are preserved.
    Existing module keys are replaced by the requested final
    module list.
    """
    current_permissions = get_role_permission_values(role)
    known_module_keys = get_all_module_keys(db)

    # Keep all non-module permissions unchanged.
    preserved_permissions = [
        permission
        for permission in current_permissions
        if permission not in known_module_keys
    ]

    normalized_modules = {
        str(key).strip()
        for key in module_keys
        if isinstance(key, str) and str(key).strip()
    }

    # Keep the original JSON list format.
    role.permissions = sorted(
        set(preserved_permissions) | normalized_modules
    )

    return sorted(normalized_modules)


def get_role_module_settings(tenant: Tenant) -> Dict[str, List[str]]:
    settings = dict(tenant.settings or {})
    raw = settings.get("role_modules") or {}

    if not isinstance(raw, dict):
        return {}

    result = {}

    for role, keys in raw.items():
        if not isinstance(keys, list):
            continue

        role_key = normalize_role_name(role)

        valid_keys = {
            str(key).strip()
            for key in keys
            if isinstance(key, str) and key.strip()
        }

        result[role_key] = sorted(valid_keys)

    return result


def get_tenant_available_module_keys(
    db: Session,
    tenant: Tenant,
    user: User
) -> set:
    enabled = set(tenant.enabled_modules or [])

    active_modules = (
        db.query(ModuleMaster)
        .filter(
            ModuleMaster.key.in_(enabled),
            ModuleMaster.is_active == True
        )
        .all()
        if enabled else []
    )

    if not is_platform_user(user):
        active_modules = [
            module for module in active_modules
            if not is_tenant_hidden(module)
        ]

    return {module.key for module in active_modules}


# =========================================================
# 1. ADD NEW MODULE
# POST /tenants/add-module
# =========================================================

@router.post("/add-module")
def add_module(
    payload: AddModulePayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_platform_admin(user)

    module_key = payload.key.strip().lower().replace(" ", "_")
    module_name = payload.name.strip()

    if not module_key or not module_name:
        raise HTTPException(
            status_code=400,
            detail="Module key and name are required"
        )

    existing_by_key = db.query(ModuleMaster).filter(
        func.lower(ModuleMaster.key) == module_key.lower()
    ).first()

    if existing_by_key:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "This module is already available. Duplicate module cannot be added.",
                "existing_module": {
                    "id": existing_by_key.id,
                    "key": existing_by_key.key,
                    "name": existing_by_key.name,
                },
            },
        )

    existing_by_name = db.query(ModuleMaster).filter(
        func.lower(ModuleMaster.name) == module_name.lower()
    ).first()

    if existing_by_name:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "A module with this name already exists. Duplicate module cannot be added.",
                "existing_module": {
                    "id": existing_by_name.id,
                    "key": existing_by_name.key,
                    "name": existing_by_name.name,
                },
            },
        )

    if payload.parent_key:
        parent = db.query(ModuleMaster).filter(
            ModuleMaster.key == payload.parent_key
        ).first()

        if not parent:
            raise HTTPException(
                status_code=400,
                detail="Parent module does not exist"
            )

    if payload.dependencies:
        dependency_modules = db.query(ModuleMaster).filter(
            ModuleMaster.key.in_(payload.dependencies),
            ModuleMaster.is_active == True
        ).all()

        found_keys = {module.key for module in dependency_modules}
        missing = set(payload.dependencies) - found_keys

        if missing:
            raise HTTPException(
                status_code=400,
                detail={
                    "message": "Some dependencies do not exist or are inactive",
                    "missing_dependencies": sorted(missing)
                }
            )

    module = ModuleMaster(
        key=module_key,
        name=module_name,
        description=payload.description,
        icon=payload.icon or "Circle",
        category=(payload.category or "core").strip().lower(),
        is_core=payload.is_core,
        default_enabled=payload.default_enabled,
        dependencies=payload.dependencies,
        is_active=payload.is_active,
        sort_order=payload.sort_order,
        parent_key=payload.parent_key,
        url_path=payload.url_path,
        is_always_on=payload.is_always_on,
    )

    try:
        db.add(module)
        db.flush()

        assigned_role = None

        if payload.role:
            role_key = normalize_role_name(payload.role)

            role = next(
                (
                    item for item in db.query(Role).all()
                    if normalize_role_name(item.name) == role_key
                ),
                None,
            )

            if not role:
                raise HTTPException(
                    status_code=404,
                    detail=f"Role '{payload.role}' not found in database",
                )

            assigned_keys = set(
                get_global_role_module_keys(role, db)
            )

            assigned_keys.add(module_key)
            assigned_keys.update(payload.dependencies or [])

            saved_keys = set_global_role_module_keys(
                role,
                assigned_keys,
                db
            )

            assigned_role = {
                "id": role.id,
                "name": normalize_role_name(role.name),
                "label": role.label or role.name,
                "is_custom": True,
                "modules": saved_keys,
            }

        db.commit()
        db.refresh(module)

        return {
            "success": True,
            "message": "Module added successfully" + (
                " and assigned to role" if assigned_role else ""
            ),
            "module": serialize_module(module),
            "assigned_role": assigned_role,
        }

    except Exception:
        db.rollback()
        raise


# =========================================================
# 2. GET ALL GLOBAL MODULES
# GET /tenants/all-modules
# =========================================================

@router.get("/all-modules")
def get_all_modules(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_platform_admin(user)

    modules = db.query(ModuleMaster).order_by(
        ModuleMaster.sort_order,
        ModuleMaster.id
    ).all()

    return {
        "modules": [serialize_module(module) for module in modules],
        "total": len(modules)
    }


# =========================================================
# 3. GET AVAILABLE MODULES FOR CURRENT TENANT
# GET /tenants/available-modules
# =========================================================

@router.get("/available-modules")
def get_available_modules(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant = get_current_tenant(db, user)

    modules = db.query(ModuleMaster).filter(
        ModuleMaster.is_active == True
    ).order_by(
        ModuleMaster.sort_order,
        ModuleMaster.id
    ).all()

    if not is_platform_user(user):
        modules = [
            module for module in modules
            if not is_tenant_hidden(module)
        ]

    enabled_keys = set(tenant.enabled_modules or [])
    overrides = get_tenant_order(tenant)

    result = []

    for module in modules:
        result.append({
            **serialize_module(module),
            "sort_order": overrides.get(
                module.key,
                module.sort_order
            ),
            "default_sort_order": module.sort_order,
            "is_enabled": module.key in enabled_keys
        })

    result.sort(
        key=lambda module: (
            module["sort_order"],
            module["id"]
        )
    )

    return {
        "modules": result,
        "total": len(result),
        "enabled_count": sum(
            1 for module in result if module["is_enabled"]
        )
    }


# =========================================================
# 4. UPDATE MODULE DETAILS
# PUT /tenants/update-module/{module_id}
# =========================================================

@router.put("/update-module/{module_id}")
def update_module(
    module_id: int,
    payload: UpdateModulePayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_platform_admin(user)

    module = db.query(ModuleMaster).filter(
        ModuleMaster.id == module_id
    ).first()

    if not module:
        raise HTTPException(
            status_code=404,
            detail="Module not found"
        )

    update_data = payload.dict(exclude_unset=True)

    if update_data.get("category"):
        update_data["category"] = (
            update_data["category"].strip().lower()
        )

    if "parent_key" in update_data and update_data["parent_key"]:
        if update_data["parent_key"] == module.key:
            raise HTTPException(
                status_code=400,
                detail="A module cannot be its own parent"
            )

        parent = db.query(ModuleMaster).filter(
            ModuleMaster.key == update_data["parent_key"]
        ).first()

        if not parent:
            raise HTTPException(
                status_code=400,
                detail="Parent module does not exist"
            )

    if (
        "dependencies" in update_data
        and update_data["dependencies"] is not None
    ):
        dependency_keys = update_data["dependencies"]

        if module.key in dependency_keys:
            raise HTTPException(
                status_code=400,
                detail="A module cannot depend on itself"
            )

        found = db.query(ModuleMaster.key).filter(
            ModuleMaster.key.in_(dependency_keys),
            ModuleMaster.is_active == True
        ).all()

        found_keys = {row[0] for row in found}
        missing = set(dependency_keys) - found_keys

        if missing:
            raise HTTPException(
                status_code=400,
                detail={
                    "message": "Invalid dependencies",
                    "missing_dependencies": sorted(missing)
                }
            )

    for field, value in update_data.items():
        setattr(module, field, value)

    try:
        db.commit()
        db.refresh(module)

        return {
            "success": True,
            "message": "Module updated successfully",
            "module": serialize_module(module)
        }

    except Exception:
        db.rollback()
        raise


# =========================================================
# 5. ACTIVATE MODULES FOR CURRENT TENANT
# POST /tenants/activate-modules
# =========================================================

@router.post("/activate-modules")
def activate_modules(
    payload: ActivateModulesPayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role not in ("admin", "super_admin"):
        raise HTTPException(
            status_code=403,
            detail="Only admins can activate modules"
        )

    tenant = get_current_tenant(db, user)

    requested_keys = set(payload.modules)

    modules = db.query(ModuleMaster).filter(
        ModuleMaster.key.in_(requested_keys),
        ModuleMaster.is_active == True
    ).all()

    module_map = {module.key: module for module in modules}

    invalid = requested_keys - set(module_map.keys())

    if invalid:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Invalid or inactive modules",
                "modules": sorted(invalid)
            }
        )

    if not is_platform_user(user):
        hidden = sorted(
            key for key, module in module_map.items()
            if is_tenant_hidden(module)
        )

        if hidden:
            raise HTTPException(
                status_code=403,
                detail=f"Not available for tenants: {', '.join(hidden)}"
            )

    modules_to_enable = set(requested_keys)
    changed = True

    while changed:
        changed = False

        for key in list(modules_to_enable):
            module = db.query(ModuleMaster).filter(
                ModuleMaster.key == key,
                ModuleMaster.is_active == True
            ).first()

            if not module:
                raise HTTPException(
                    status_code=400,
                    detail=f"Module '{key}' is unavailable"
                )

            for dependency in module.dependencies or []:
                if dependency not in modules_to_enable:
                    modules_to_enable.add(dependency)
                    changed = True

    valid_modules = db.query(ModuleMaster).filter(
        ModuleMaster.key.in_(modules_to_enable),
        ModuleMaster.is_active == True
    ).all()

    valid_keys = {module.key for module in valid_modules}

    if modules_to_enable - valid_keys:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "One or more dependencies are unavailable",
                "modules": sorted(modules_to_enable - valid_keys)
            }
        )

    current_modules = set(tenant.enabled_modules or [])
    previous_modules = current_modules.copy()

    current_modules.update(modules_to_enable)
    tenant.enabled_modules = sorted(current_modules)

    try:
        db.commit()
        db.refresh(tenant)

        return {
            "success": True,
            "message": "Modules activated successfully",
            "modules": tenant.enabled_modules,
            "added_modules": sorted(
                current_modules - previous_modules
            ),
            "total_enabled": len(tenant.enabled_modules)
        }

    except Exception:
        db.rollback()
        raise


# =========================================================
# 5a. DEACTIVATE MODULES FOR CURRENT TENANT
# POST /tenants/deactivate-modules
# =========================================================

@router.post("/deactivate-modules")
def deactivate_modules(
    payload: DeactivateModulesPayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role not in ("admin", "super_admin"):
        raise HTTPException(
            status_code=403,
            detail="Only admins can deactivate modules"
        )

    tenant = get_current_tenant(db, user)

    requested = set(payload.modules)
    current = set(tenant.enabled_modules or [])

    not_enabled = requested - current

    if not_enabled:
        raise HTTPException(
            status_code=400,
            detail=(
                "Modules are not enabled: "
                + ", ".join(sorted(not_enabled))
            )
        )

    remaining = current - requested

    still_enabled = db.query(ModuleMaster).filter(
        ModuleMaster.key.in_(remaining),
        ModuleMaster.is_active == True
    ).all() if remaining else []

    blocking = []

    for module in still_enabled:
        needed = sorted(
            set(module.dependencies or []) & requested
        )

        if needed:
            blocking.append(
                f"{module.key} needs {', '.join(needed)}"
            )

    if blocking:
        raise HTTPException(
            status_code=400,
            detail="Disable these first: " + "; ".join(blocking)
        )

    tenant.enabled_modules = sorted(remaining)

    if hasattr(tenant, "module_order"):
        tenant.module_order = {
            key: value
            for key, value in get_tenant_order(tenant).items()
            if key not in requested
        }

    try:
        db.commit()
        db.refresh(tenant)

        return {
            "success": True,
            "message": "Modules deactivated successfully",
            "modules": tenant.enabled_modules,
            "removed_modules": sorted(requested),
            "total_enabled": len(tenant.enabled_modules)
        }

    except Exception:
        db.rollback()
        raise


# =========================================================
# 5b. CHANGE MENU ORDER FOR CURRENT TENANT
# PUT /tenants/my-module-order
# =========================================================

@router.put("/my-module-order")
def set_my_module_order(
    payload: ModuleOrderPayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.role not in ("admin", "super_admin"):
        raise HTTPException(
            status_code=403,
            detail="Only admins can change menu order"
        )

    tenant = get_current_tenant(db, user)

    if not payload.order:
        raise HTTPException(
            status_code=400,
            detail="Order cannot be empty"
        )

    allowed = set(tenant.enabled_modules or [])
    unknown = set(payload.order.keys()) - allowed

    if unknown:
        raise HTTPException(
            status_code=400,
            detail=(
                "Modules not enabled for this tenant: "
                + ", ".join(sorted(unknown))
            )
        )

    merged = get_tenant_order(tenant)
    merged.update({
        key: int(position)
        for key, position in payload.order.items()
    })

    tenant.module_order = merged

    try:
        db.commit()
        db.refresh(tenant)

        return {
            "success": True,
            "message": "Menu order saved",
            "order": get_tenant_order(tenant)
        }

    except Exception:
        db.rollback()
        raise


# =========================================================
# 5c. ROLE-WISE GLOBAL MODULE ASSIGNMENT
# =========================================================

@router.get("/role-module-roles")
def get_role_module_roles(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_platform_admin(user)

    roles = db.query(Role).order_by(
        Role.label,
        Role.name
    ).all()

    result = []

    for role in roles:
        assigned = get_global_role_module_keys(role, db)

        result.append({
            "id": role.id,
            "name": normalize_role_name(role.name),
            "label": role.label or role.name,
            "is_custom": True,
            "assigned_modules_count": len(assigned),
        })

    return {
        "roles": result,
        "total": len(result)
    }


@router.get("/role-modules/{role_name}")
def get_role_modules(
    role_name: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_platform_admin(user)

    role_data = get_assignable_role(db, role_name)

    role = db.query(Role).filter(
        Role.id == role_data["id"]
    ).first()

    assigned_keys = set(
        get_global_role_module_keys(role, db)
    )

    modules = db.query(ModuleMaster).filter(
        ModuleMaster.is_active == True
    ).order_by(
        ModuleMaster.sort_order,
        ModuleMaster.id
    ).all()

    module_rows = [
        {
            **serialize_module(module),
            "is_assigned": module.key in assigned_keys,
            "is_enabled_for_tenant": None,
        }
        for module in modules
    ]

    module_rows.sort(
        key=lambda item: (
            not item["is_assigned"],
            item["sort_order"],
            item["id"],
        )
    )

    assigned_module_details = [
        item for item in module_rows
        if item["is_assigned"]
    ]

    available_modules = [
        item for item in module_rows
        if not item["is_assigned"]
    ]

    return {
        "role": role_data,
        "assigned_modules": sorted(assigned_keys),
        "assigned_module_details": assigned_module_details,
        "available_modules": available_modules,
        "modules": module_rows,
        "total": len(module_rows),
        "assigned_count": len(assigned_module_details),
        "unassigned_count": len(available_modules),
        "assignment_scope": "global",
    }


@router.post("/role-modules")
def save_role_modules(
    payload: RoleModuleAssignmentPayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Save the final global module assignment for a role.

    payload.modules contains actual ModuleMaster.key values only.
    Permission actions such as dashboard:create are preserved.
    """
    require_platform_admin(user)

    role_data = get_assignable_role(db, payload.role)

    role = db.query(Role).filter(
        Role.id == role_data["id"]
    ).first()

    requested_keys = {
        str(key).strip()
        for key in payload.modules
        if isinstance(key, str) and key.strip()
    }

    requested_modules = (
        db.query(ModuleMaster)
        .filter(
            ModuleMaster.key.in_(requested_keys),
            ModuleMaster.is_active == True,
        )
        .all()
        if requested_keys else []
    )

    module_map = {
        module.key: module
        for module in requested_modules
    }

    invalid = requested_keys - set(module_map)

    if invalid:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Unknown or inactive modules",
                "modules": sorted(invalid)
            },
        )

    # Include active dependencies automatically.
    modules_to_assign = set(requested_keys)
    pending = list(requested_keys)

    while pending:
        current = pending.pop()
        module = module_map.get(current)

        if not module:
            continue

        for dependency in module.dependencies or []:
            if dependency in modules_to_assign:
                continue

            dependency_module = db.query(ModuleMaster).filter(
                ModuleMaster.key == dependency,
                ModuleMaster.is_active == True,
            ).first()

            if not dependency_module:
                raise HTTPException(
                    status_code=400,
                    detail=f"Dependency '{dependency}' is unavailable",
                )

            modules_to_assign.add(dependency)
            module_map[dependency] = dependency_module
            pending.append(dependency)

    # This replaces only module keys.
    # Permission actions and "*" remain untouched.
    saved_keys = set_global_role_module_keys(
        role,
        modules_to_assign,
        db
    )

    try:
        db.commit()
        db.refresh(role)

    except Exception:
        db.rollback()
        raise

    return {
        "success": True,
        "message": "Global role modules assigned successfully",
        "role": role_data,
        "modules": saved_keys,
        "total": len(saved_keys),
        "assignment_scope": "global",
    }


# =========================================================
# 6. GET CURRENT USER MODULES (SIDEBAR MENU)
# GET /tenants/my-modules
# =========================================================

@router.get("/my-modules")
def get_my_modules(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    overrides: Dict[str, int] = {}

    # Super admin gets all active modules.
    if current_user.role == "super_admin":
        all_modules = db.query(ModuleMaster).filter(
            ModuleMaster.is_active == True
        ).order_by(
            ModuleMaster.sort_order
        ).all()

    else:
        tenant = get_current_tenant(db, current_user)

        overrides = get_tenant_order(tenant)

        current_role_name = normalize_role_name(
            current_user.role
        )

        db_roles = db.query(Role).all()

        matched_role = next(
            (
                role for role in db_roles
                if normalize_role_name(role.name) == current_role_name
            ),
            None,
        )

        assigned_keys = (
            set(get_global_role_module_keys(matched_role, db))
            if matched_role else set()
        )

        enabled_keys = set(assigned_keys)

        # Include active parent modules for assigned child modules
        # so that the sidebar tree can be displayed correctly.
        if enabled_keys:
            active_module_lookup = {
                module.key: module
                for module in db.query(ModuleMaster).filter(
                    ModuleMaster.is_active == True
                ).all()
            }

            pending_keys = list(enabled_keys)

            while pending_keys:
                current_key = pending_keys.pop()
                current_module = active_module_lookup.get(
                    current_key
                )

                if not current_module or not current_module.parent_key:
                    continue

                parent_key = current_module.parent_key

                if (
                    parent_key not in enabled_keys
                    and parent_key in active_module_lookup
                ):
                    enabled_keys.add(parent_key)
                    pending_keys.append(parent_key)

        if not enabled_keys:
            return {"modules": []}

        all_modules = db.query(ModuleMaster).filter(
            ModuleMaster.key.in_(enabled_keys),
            ModuleMaster.is_active == True
        ).order_by(
            ModuleMaster.sort_order
        ).all()

    # Tenants never see platform-only modules.
    if not is_platform_user(current_user):
        all_modules = [
            module for module in all_modules
            if not is_tenant_hidden(module)
        ]

    # Build sidebar menu tree.
    module_map = {}

    for module in all_modules:
        module_map[module.key] = {
            "key": module.key,
            "title": module.name,
            "icon": module.icon or "Circle",
            "url": module.url_path or f"/{module.key}",
            "parent_key": module.parent_key,
            "category": (module.category or "other").lower(),
            "sort_order": overrides.get(
                module.key,
                module.sort_order
            ),
            "children": [],
        }

    top_level = []

    for module in all_modules:
        node = module_map[module.key]

        if (
            module.parent_key
            and module.parent_key in module_map
        ):
            module_map[module.parent_key]["children"].append(node)
        else:
            top_level.append(node)

    sort_key = lambda item: item.get("sort_order", 999)

    for node in module_map.values():
        node["children"].sort(key=sort_key)

    top_level.sort(key=sort_key)

    groups = {}

    for node in top_level:
        category = node["category"] or "other"

        if category not in groups:
            groups[category] = {
                "key": category,
                "label": category.upper(),
                "icon": CATEGORY_ICONS.get(
                    category,
                    "Layers"
                ),
                "items": [],
            }

        groups[category]["items"].append(node)

    sorted_groups = sorted(
        groups.values(),
        key=lambda group: (
            CATEGORY_ORDER.index(group["key"])
            if group["key"] in CATEGORY_ORDER
            else 999
        )
    )

    return {"modules": sorted_groups}
