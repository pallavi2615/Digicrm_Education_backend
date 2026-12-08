from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.models.tenant import Tenant
from app.models.master import ModuleMaster, FeatureMaster
from app.core.module_templates import MODULE_TEMPLATES
from app.services.tenant_onboarding_service import (
    activate_modules_for_tenant,
    deactivate_modules_for_tenant,
)

router = APIRouter(prefix="/tenants", tags=["Tenant Modules"])


# =========================================================
# CATEGORIES (sidebar groups)
# =========================================================

CATEGORY_ICONS = {
    "core": "Layers",
    "sales": "KanbanSquare",
    "fintech": "Landmark",
    "education": "GraduationCap",   # NEW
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
    "education",                    # NEW
    "marketing",
    "support",
    "ops",
    "analytics",
    "system",
    "admin",
]


# Platform-only modules: super admin / platform admin see them, tenants never do
# (hidden from sidebar, from available-modules, and cannot be activated).
TENANT_HIDDEN_CATEGORIES = {"fintech"}
TENANT_HIDDEN_KEYS = {"industry_workspace"}


# =========================================================
# REQUEST SCHEMAS
# =========================================================

class ActivateModulesPayload(BaseModel):
    modules: List[str] = Field(..., min_items=1)


class DeactivateModulesPayload(BaseModel):
    modules: List[str] = Field(..., min_items=1)


class ModuleOrderPayload(BaseModel):
    # {"module_key": position}  -> saved for the CURRENT tenant only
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
    """
    Global module catalog management.
    Only platform admin or super admin can create/edit modules.
    """

    if user.role == "super_admin":
        return

    if user.role == "admin" and user.tenant_id == 1:
        return

    raise HTTPException(
        status_code=403,
        detail="Only platform admin can manage global modules"
    )


def is_platform_user(user: User) -> bool:
    """Same rule as require_platform_admin, but returns a bool."""
    return user.role == "super_admin" or (user.role == "admin" and user.tenant_id == 1)


def is_tenant_hidden(module: ModuleMaster) -> bool:
    """True for modules tenants must not see or activate."""
    return (
        (module.category or "").strip().lower() in TENANT_HIDDEN_CATEGORIES
        or module.key in TENANT_HIDDEN_KEYS
    )


def get_tenant_order(tenant: Tenant) -> Dict[str, int]:
    """
    Per-tenant menu order overrides.
    getattr keeps the app working even before the module_order column exists.
    """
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


# =========================================================
# 1. ADD NEW MODULE            (SUPER ADMIN ONLY)
# POST /tenants/add-module
# =========================================================

@router.post("/add-module")
def add_module(
    payload: AddModulePayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Create a new module in global module_master catalog.
    Only platform admin can add modules.
    """

    require_platform_admin(user)

    module_key = payload.key.strip().lower().replace(" ", "_")
    module_name = payload.name.strip()

    if not module_key or not module_name:
        raise HTTPException(
            status_code=400,
            detail="Module key and name are required"
        )

    existing = db.query(ModuleMaster).filter(
        ModuleMaster.key == module_key
    ).first()

    if existing:
        raise HTTPException(
            status_code=409,
            detail=f"Module '{module_key}' already exists"
        )

    # Validate parent module
    if payload.parent_key:
        parent = db.query(ModuleMaster).filter(
            ModuleMaster.key == payload.parent_key
        ).first()

        if not parent:
            raise HTTPException(
                status_code=400,
                detail="Parent module does not exist"
            )

    # Validate dependencies
    if payload.dependencies:
        dependency_modules = db.query(ModuleMaster).filter(
            ModuleMaster.key.in_(payload.dependencies),
            ModuleMaster.is_active == True
        ).all()

        found_keys = {m.key for m in dependency_modules}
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
        db.commit()
        db.refresh(module)

        return {
            "success": True,
            "message": "Module added successfully",
            "module": serialize_module(module)
        }

    except Exception:
        db.rollback()
        raise


# =========================================================
# 2. GET ALL MODULES IN GLOBAL CATALOG   (SUPER ADMIN ONLY)
# GET /tenants/all-modules
# =========================================================

@router.get("/all-modules")
def get_all_modules(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Return all modules from global catalog.
    Platform admin can see active and inactive modules.
    """

    require_platform_admin(user)

    modules = db.query(ModuleMaster).order_by(
        ModuleMaster.sort_order,
        ModuleMaster.id
    ).all()

    return {
        "modules": [serialize_module(m) for m in modules],
        "total": len(modules)
    }


# =========================================================
# 3. GET AVAILABLE MODULES FOR CURRENT TENANT   (TENANT)
# GET /tenants/available-modules
# =========================================================

@router.get("/available-modules")
def get_available_modules(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Return active global modules and current tenant activation status.
    sort_order is the tenant's own order when they have changed it.
    """

    tenant = get_current_tenant(db, user)

    modules = db.query(ModuleMaster).filter(
        ModuleMaster.is_active == True
    ).order_by(
        ModuleMaster.sort_order,
        ModuleMaster.id
    ).all()

    if not is_platform_user(user):
        modules = [m for m in modules if not is_tenant_hidden(m)]

    enabled_keys = set(tenant.enabled_modules or [])
    overrides = get_tenant_order(tenant)

    result = []

    for module in modules:
        result.append({
            **serialize_module(module),
            "sort_order": overrides.get(module.key, module.sort_order),
            "default_sort_order": module.sort_order,
            "is_enabled": (
                module.key in enabled_keys or module.is_always_on
            )
        })

    result.sort(key=lambda m: (m["sort_order"], m["id"]))

    return {
        "modules": result,
        "total": len(result),
        "enabled_count": sum(
            1 for m in result if m["is_enabled"]
        )
    }


# =========================================================
# 4. UPDATE MODULE DETAILS   (SUPER ADMIN ONLY)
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
        update_data["category"] = update_data["category"].strip().lower()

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

    if "dependencies" in update_data and update_data["dependencies"] is not None:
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
# 5. ACTIVATE / ADD MODULES TO CURRENT TENANT   (TENANT ADMIN)
# POST /tenants/activate-modules
# =========================================================

@router.post("/activate-modules")
def activate_modules(
    payload: ActivateModulesPayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Activate modules for current tenant.
    Existing modules are preserved.
    """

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

    module_map = {m.key: m for m in modules}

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
        hidden = sorted(k for k, m in module_map.items() if is_tenant_hidden(m))

        if hidden:
            raise HTTPException(
                status_code=403,
                detail=f"Not available for tenants: {', '.join(hidden)}"
            )

    # Automatically include dependencies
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

    # Validate all resolved modules
    valid_modules = db.query(ModuleMaster).filter(
        ModuleMaster.key.in_(modules_to_enable),
        ModuleMaster.is_active == True
    ).all()

    valid_keys = {m.key for m in valid_modules}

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

    # Keep always-on modules
    always_on = db.query(ModuleMaster.key).filter(
        ModuleMaster.is_active == True,
        ModuleMaster.is_always_on == True
    ).all()

    current_modules.update(row[0] for row in always_on)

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
# 5a. DEACTIVATE MODULES FOR CURRENT TENANT   (TENANT ADMIN)
# POST /tenants/deactivate-modules
# =========================================================

@router.post("/deactivate-modules")
def deactivate_modules(
    payload: DeactivateModulesPayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Disable modules for the current tenant only.
    - always-on modules cannot be disabled
    - a module cannot be disabled while another enabled module depends on it
    """

    if user.role not in ("admin", "super_admin"):
        raise HTTPException(
            status_code=403,
            detail="Only admins can deactivate modules"
        )

    tenant = get_current_tenant(db, user)

    requested = set(payload.modules)
    current = set(tenant.enabled_modules or [])

    always_on = {
        row[0] for row in db.query(ModuleMaster.key).filter(
            ModuleMaster.is_active == True,
            ModuleMaster.is_always_on == True
        ).all()
    }

    locked = requested & always_on
    if locked:
        raise HTTPException(
            status_code=400,
            detail=f"Always-on modules cannot be disabled: {', '.join(sorted(locked))}"
        )

    not_enabled = requested - current
    if not_enabled:
        raise HTTPException(
            status_code=400,
            detail=f"Modules are not enabled: {', '.join(sorted(not_enabled))}"
        )

    remaining = current - requested

    # Block if a module that stays enabled still depends on one being removed
    still_enabled = db.query(ModuleMaster).filter(
        ModuleMaster.key.in_(remaining),
        ModuleMaster.is_active == True
    ).all() if remaining else []

    blocking = []
    for m in still_enabled:
        needed = sorted(set(m.dependencies or []) & requested)
        if needed:
            blocking.append(f"{m.key} needs {', '.join(needed)}")

    if blocking:
        raise HTTPException(
            status_code=400,
            detail="Disable these first: " + "; ".join(blocking)
        )

    tenant.enabled_modules = sorted(remaining)

    # drop saved menu order for the removed modules
    if hasattr(tenant, "module_order"):
        tenant.module_order = {
            k: v for k, v in get_tenant_order(tenant).items() if k not in requested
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
# 5b. CHANGE MENU ORDER FOR CURRENT TENANT   (TENANT ADMIN)
# PUT /tenants/my-module-order
# =========================================================

@router.put("/my-module-order")
def set_my_module_order(
    payload: ModuleOrderPayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Tenant admin changes the menu order of ITS OWN workspace only.
    The global catalog (module_master) is never touched.
    """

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

    always_on = db.query(ModuleMaster.key).filter(
        ModuleMaster.is_active == True,
        ModuleMaster.is_always_on == True
    ).all()

    allowed = set(tenant.enabled_modules or []) | {row[0] for row in always_on}

    unknown = set(payload.order.keys()) - allowed

    if unknown:
        raise HTTPException(
            status_code=400,
            detail=f"Modules not enabled for this tenant: {', '.join(sorted(unknown))}"
        )

    merged = get_tenant_order(tenant)
    merged.update({key: int(pos) for key, pos in payload.order.items()})

    # assign a NEW dict so SQLAlchemy detects the JSON change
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
# 6. GET CURRENT TENANT MODULES (SIDEBAR MENU)   (EVERY USER)
# GET /tenants/my-modules
# =========================================================

@router.get("/my-modules")
def get_my_modules(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    overrides: Dict[str, int] = {}

    # Super admin gets all active modules
    if current_user.role == "super_admin":
        all_modules = db.query(ModuleMaster).filter(
            ModuleMaster.is_active == True
        ).order_by(ModuleMaster.sort_order).all()

    else:
        tenant = get_current_tenant(db, current_user)

        overrides = get_tenant_order(tenant)

        enabled_keys = set(tenant.enabled_modules or [])

        # Always-on modules are included automatically
        always_on = db.query(ModuleMaster).filter(
            ModuleMaster.is_always_on == True,
            ModuleMaster.is_active == True
        ).all()

        for module in always_on:
            enabled_keys.add(module.key)

        if not enabled_keys:
            return {"modules": []}

        all_modules = db.query(ModuleMaster).filter(
            ModuleMaster.key.in_(enabled_keys),
            ModuleMaster.is_active == True
        ).order_by(ModuleMaster.sort_order).all()

    # Tenants never see platform-only modules, even if already enabled earlier
    if not is_platform_user(current_user):
        all_modules = [m for m in all_modules if not is_tenant_hidden(m)]

    # Build menu tree (tenant order overrides the catalog order)
    module_map = {}

    for module in all_modules:
        module_map[module.key] = {
            "key": module.key,
            "title": module.name,
            "icon": module.icon or "Circle",
            "url": module.url_path or f"/{module.key}",
            "parent_key": module.parent_key,
            "category": (module.category or "other").lower(),
            "sort_order": overrides.get(module.key, module.sort_order),
            "children": [],
        }

    top_level = []

    for module in all_modules:
        node = module_map[module.key]

        if module.parent_key and module.parent_key in module_map:
            module_map[module.parent_key]["children"].append(node)
        else:
            top_level.append(node)

    sort_key = lambda x: x.get("sort_order", 999)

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
                "icon": CATEGORY_ICONS.get(category, "Layers"),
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