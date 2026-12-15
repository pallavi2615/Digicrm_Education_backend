
import json
import secrets
from datetime import date, datetime, timezone
from typing import Optional, List
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field as PydanticField
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.core.deps import get_current_user
from app.core.security import hash_password
from app.models.user import User
from app.models.role import Role
from app.models.student import StudentProfile
from app.models.student_form import (
    StudentFormVersion,
    StudentFormSection,
    StudentFormField,
    StudentFormSubmission,
)

router = APIRouter(prefix="/student-forms", tags=["Student Master Registration"])


# ============================================================
# FIELD CONFIGURATION
# ============================================================

FRONTEND_TO_DB_TYPE = {
    "text": "text",
    "email": "email",
    "tel": "phone",
    "phone": "phone",
    "number": "number",
    "date": "date",
    "select": "dropdown",
    "dropdown": "dropdown",
    "textarea": "textarea",
    "checkbox": "checkbox",
    "radio": "radio",
    "file": "file",
    "multi_select": "multi_select",
}

DB_TO_FRONTEND_TYPE = {
    v: k for k, v in FRONTEND_TO_DB_TYPE.items()
}

PROFILE_FIELDS = {
    "date_of_birth", "gender", "nationality", "address", "city", "state",
    "country", "postal_code", "guardian_name", "guardian_relationship",
    "guardian_phone", "guardian_email", "emergency_contact_name",
    "emergency_contact_phone", "last_qualification", "previous_institution",
    "passing_year", "percentage", "interested_course", "academic_info",
}

DEFAULT_FIELDS = [
    {
        "name": "full_name",
        "label": "Full Name",
        "type": "text",
        "required": True,
    },
    {
        "name": "email",
        "label": "Email",
        "type": "email",
        "required": True,
    },
    {
        "name": "phone",
        "label": "Phone Number",
        "type": "tel",
        "required": True,
    },
]

CORE_FIELD_KEYS = {"full_name", "email", "phone"}

CORE_FIELD_DB_TYPES = {
    item["name"]: FRONTEND_TO_DB_TYPE[item["type"]]
    for item in DEFAULT_FIELDS
}

LEGACY_DEFAULT_FIELD_KEYS = {
    "date_of_birth", "gender", "address"
}

STUDENT_CREATE_PERMS = (
    "students.create",
    "student_forms.manage",
)

STUDENT_READ_PERMS = (
    "students.read",
    "students.create",
    "student_forms.manage",
)

STUDENT_UPDATE_PERMS = (
    "students.update",
    "students.create",
    "student_forms.manage",
)

STUDENT_SUBMIT_PERMS = (
    "students.submit",
    "students.create",
    "student_forms.manage",
)


# ============================================================
# REQUEST SCHEMAS
# ============================================================

class FormFieldInput(BaseModel):
    id: Optional[int] = None
    name: Optional[str] = None
    key: Optional[str] = None
    label: str
    type: str = "text"
    required: bool = False
    options: Optional[list] = None
    placeholder: Optional[str] = None


class FormSaveRequest(BaseModel):
    fields: List[FormFieldInput] = PydanticField(default_factory=list)


class DraftRequest(BaseModel):
    tenant_id: Optional[int] = None
    form_data: dict = PydanticField(default_factory=dict)


class DraftUpdateRequest(BaseModel):
    form_data: dict


class SubmitRequest(BaseModel):
    tenant_id: Optional[int] = None
    submission_id: Optional[int] = None
    form_data: dict


# ============================================================
# PERMISSION HELPERS
# ============================================================

def has_permission(role_permissions, required: str) -> bool:
    if isinstance(role_permissions, str):
        try:
            role_permissions = json.loads(role_permissions)
        except (ValueError, TypeError):
            return False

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
    name = (user.role or "").strip().lower()

    if not name:
        return None

    return (
        db.query(Role)
        .filter(func.lower(func.trim(Role.name)) == name)
        .first()
    )


def is_global_admin(user: User, db: Session) -> bool:
    role = get_user_role(user, db)

    if not role:
        return False

    role_name = (
        (role.name or "")
        .strip()
        .lower()
        .replace("-", "_")
        .replace(" ", "_")
    )

    return (
        role_name in {"super_admin", "superadmin"}
        or has_permission(role.permissions, "*")
    )


def require_any_permission(*required: str):
    """
    Allow request if user has at least one required permission.
    Global admins always pass.
    """

    def checker(
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ):
        role = get_user_role(user, db)

        if not role:
            raise HTTPException(
                status_code=403,
                detail=f"Role not found for user role: {user.role!r}",
            )

        if is_global_admin(user, db):
            return user

        if any(
            has_permission(role.permissions, permission)
            for permission in required
        ):
            return user

        raise HTTPException(
            status_code=403,
            detail=f"Permission required: {required[0]}",
        )

    return checker


def require_permission(required: str):
    return require_any_permission(required)


def require_student_form_builder_access():
    """
    Form builder access rules:

    1. Super admin: full access.
    2. Admin: access when new_student module is assigned.
    3. Other roles: require student_forms.manage.
    """

    def checker(
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ):
        role = get_user_role(user, db)

        if not role:
            raise HTTPException(
                status_code=403,
                detail=f"Role not found for user role: {user.role!r}",
            )

        if is_global_admin(user, db):
            return user

        role_name = (
            (role.name or "")
            .strip()
            .lower()
            .replace("-", "_")
            .replace(" ", "_")
        )

        if (
            role_name == "admin"
            and has_permission(role.permissions, "new_student")
        ):
            return user

        if has_permission(
            role.permissions,
            "student_forms.manage",
        ):
            return user

        raise HTTPException(
            status_code=403,
            detail=(
                "Permission required: student_forms.manage "
                "or admin new_student module"
            ),
        )

    return checker


def require_student_form_access():
    """
    Student registration runtime access.

    Supports:
    - students.create
    - student_forms.manage
    - new_student module
    - global admin
    """

    def checker(
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ):
        role = get_user_role(user, db)

        if not role:
            raise HTTPException(
                status_code=403,
                detail=f"Role not found for user role: {user.role!r}",
            )

        if is_global_admin(user, db):
            return user

        permissions = role.permissions or []

        allowed = (
            has_permission(permissions, "students.create")
            or has_permission(permissions, "student_forms.manage")
            or has_permission(permissions, "new_student")
        )

        if not allowed:
            raise HTTPException(
                status_code=403,
                detail="Permission required: new_student",
            )

        return user

    return checker


# ============================================================
# TENANT HELPER
# ============================================================

def resolve_tenant_id(
    user: User,
    requested_tenant_id,
    db: Session,
):
    if user.tenant_id:

        if (
            requested_tenant_id
            and requested_tenant_id != user.tenant_id
            and not is_global_admin(user, db)
        ):
            raise HTTPException(
                status_code=403,
                detail="Cannot access another tenant",
            )

        return (
            requested_tenant_id
            if requested_tenant_id and is_global_admin(user, db)
            else user.tenant_id
        )

    if requested_tenant_id:
        return requested_tenant_id

    raise HTTPException(
        status_code=400,
        detail="tenant_id is required for users without a tenant",
    )


# ============================================================
# FORM HELPERS
# ============================================================

def make_key(value: str) -> str:
    import re

    key = (value or "").strip().lower()
    key = re.sub(r"[^a-z0-9]+", "_", key).strip("_")

    if not key:
        raise HTTPException(
            status_code=422,
            detail="Field label must contain letters or numbers",
        )

    return key


def get_form_for_tenant(
    db: Session,
    tenant_id: int,
    create: bool = True,
    created_by: Optional[int] = None,
):
    """
    One internal form record per tenant.

    Version/section tables remain internal because existing submissions
    reference form_version_id.
    """

    version = (
        db.query(StudentFormVersion)
        .filter(StudentFormVersion.tenant_id == tenant_id)
        .order_by(StudentFormVersion.version_no.desc())
        .first()
    )

    if not version and not create:
        raise HTTPException(
            status_code=404,
            detail="Student registration form not found",
        )

    if not version:
        version = StudentFormVersion(
            tenant_id=tenant_id,
            version_no=1,
            status="published",
            created_by=created_by,
        )
        db.add(version)
        db.flush()

    section = (
        db.query(StudentFormSection)
        .filter(StudentFormSection.version_id == version.id)
        .order_by(StudentFormSection.id.asc())
        .first()
    )

    if not section:
        section = StudentFormSection(
            version_id=version.id,
            key="student_registration",
            label="Student Registration",
            description=None,
            sort_order=0,
            is_active=True,
        )
        db.add(section)
        db.flush()

    sections = (
        db.query(StudentFormSection)
        .filter(
            StudentFormSection.version_id == version.id,
            StudentFormSection.is_active.is_(True),
        )
        .order_by(
            StudentFormSection.sort_order,
            StudentFormSection.id,
        )
        .all()
    )

    active_fields = []

    for current_section in sections:
        active_fields.extend(
            db.query(StudentFormField)
            .filter(
                StudentFormField.section_id == current_section.id,
                StudentFormField.is_active.is_(True),
            )
            .order_by(
                StudentFormField.sort_order,
                StudentFormField.id,
            )
            .all()
        )

    # Remove old sample defaults, without affecting custom fields.
    for old_field in active_fields:
        if old_field.key in LEGACY_DEFAULT_FIELD_KEYS:
            old_field.is_active = False

    active_fields = [
        field
        for field in active_fields
        if field.key not in LEGACY_DEFAULT_FIELD_KEYS
    ]

    if create:
        active_keys = {
            field.key for field in active_fields
        }

        for index, item in enumerate(DEFAULT_FIELDS):
            if item["name"] in active_keys:
                continue

            db.add(
                StudentFormField(
                    section_id=section.id,
                    key=item["name"],
                    label=item["label"],
                    field_type=FRONTEND_TO_DB_TYPE[item["type"]],
                    placeholder=item["label"],
                    help_text=None,
                    is_required=item["required"],
                    sort_order=index,
                    options=item.get("options"),
                    validation={},
                    conditional_rules={},
                    maps_to_profile_field=None,
                    is_active=True,
                )
            )

        db.flush()

        active_fields = (
            db.query(StudentFormField)
            .join(
                StudentFormSection,
                StudentFormField.section_id == StudentFormSection.id,
            )
            .filter(
                StudentFormSection.version_id == version.id,
                StudentFormSection.is_active.is_(True),
                StudentFormField.is_active.is_(True),
            )
            .order_by(
                StudentFormField.sort_order,
                StudentFormField.id,
            )
            .all()
        )

    return version, section, active_fields


def find_inactive_field(
    db: Session,
    version_id: int,
    key: str,
):
    return (
        db.query(StudentFormField)
        .join(
            StudentFormSection,
            StudentFormField.section_id == StudentFormSection.id,
        )
        .filter(
            StudentFormSection.version_id == version_id,
            StudentFormField.key == key,
            StudentFormField.is_active.is_(False),
        )
        .first()
    )


def serialize_frontend_field(field):
    return {
        "id": field.id,
        "name": field.key,
        "label": field.label,
        "type": DB_TO_FRONTEND_TYPE.get(
            field.field_type,
            field.field_type,
        ),
        "required": bool(field.is_required),
        "options": field.options or [],
        "placeholder": field.placeholder or field.label,
    }


def get_submission(
    db: Session,
    submission_id: int,
):
    submission = (
        db.query(StudentFormSubmission)
        .filter(StudentFormSubmission.id == submission_id)
        .first()
    )

    if not submission:
        raise HTTPException(
            status_code=404,
            detail="Student submission not found",
        )

    return submission


def get_fields_for_version(
    db: Session,
    version_id: int,
):
    sections = (
        db.query(StudentFormSection)
        .filter(
            StudentFormSection.version_id == version_id,
            StudentFormSection.is_active.is_(True),
        )
        .all()
    )

    fields = []

    for section in sections:
        fields.extend(
            db.query(StudentFormField)
            .filter(
                StudentFormField.section_id == section.id,
                StudentFormField.is_active.is_(True),
            )
            .order_by(
                StudentFormField.sort_order,
                StudentFormField.id,
            )
            .all()
        )

    return fields


# ============================================================
# VALIDATION HELPERS
# ============================================================

def validate_form_data(
    fields,
    data: dict,
    require_required=False,
):
    if not isinstance(data, dict):
        raise HTTPException(
            status_code=422,
            detail="form_data must be a JSON object",
        )

    allowed = {
        field.key for field in fields
    }

    unknown = set(data) - allowed

    if unknown:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Unknown form fields",
                "fields": sorted(unknown),
            },
        )

    errors = []

    for field in fields:
        value = data.get(field.key)

        if (
            require_required
            and field.is_required
            and value in (None, "", [], {})
        ):
            errors.append(
                f"{field.label} is required"
            )

        if value in (None, "", [], {}):
            continue

        if field.field_type == "email":
            if not isinstance(value, str) or "@" not in value:
                errors.append(
                    f"{field.label} must be a valid email"
                )

        if field.field_type == "number":
            try:
                float(value)
            except (ValueError, TypeError):
                errors.append(
                    f"{field.label} must be a valid number"
                )

        if field.field_type == "date":
            try:
                date.fromisoformat(value) if isinstance(value, str) else None
            except (ValueError, TypeError):
                errors.append(
                    f"{field.label} must be in YYYY-MM-DD format"
                )

        if field.field_type == "dropdown":
            options = field.options or []

            option_values = [
                item.get("value") if isinstance(item, dict) else item
                for item in options
            ]

            if option_values and value not in option_values:
                errors.append(
                    f"Invalid option for {field.label}"
                )

    if errors:
        raise HTTPException(
            status_code=422,
            detail={"validation_errors": errors},
        )

    return fields


def completion(fields, data):
    if not fields:
        return 100

    done = sum(
        1
        for field in fields
        if data.get(field.key) not in (None, "", [], {})
    )

    return round(done / len(fields) * 100)


def convert_profile_values(values):
    values = dict(values)

    if values.get("date_of_birth"):
        try:
            values["date_of_birth"] = date.fromisoformat(
                values["date_of_birth"]
            )
        except (ValueError, TypeError):
            raise HTTPException(
                status_code=422,
                detail="date_of_birth must be in YYYY-MM-DD format",
            )
    else:
        values["date_of_birth"] = None

    if values.get("passing_year") not in (None, ""):
        try:
            values["passing_year"] = int(
                values["passing_year"]
            )
        except (ValueError, TypeError):
            raise HTTPException(
                status_code=422,
                detail="passing_year must be a valid year",
            )
    else:
        values["passing_year"] = None

    if values.get("percentage") not in (None, ""):
        try:
            values["percentage"] = float(
                values["percentage"]
            )
        except (ValueError, TypeError):
            raise HTTPException(
                status_code=422,
                detail="percentage must be a valid number",
            )

        if not 0 <= values["percentage"] <= 100:
            raise HTTPException(
                status_code=422,
                detail="percentage must be between 0 and 100",
            )
    else:
        values["percentage"] = None

    return values


# ============================================================
# ADMIN FORM BUILDER
# ============================================================

@router.get("/form")
def get_form(
    db: Session = Depends(get_db),
    user: User = Depends(require_student_form_builder_access()),
):
    if not user.tenant_id:
        raise HTTPException(
            status_code=403,
            detail="Tenant access required",
        )

    try:
        version, section, fields = get_form_for_tenant(
            db,
            user.tenant_id,
            created_by=user.id,
        )

        db.commit()

        return {
            "fields": [
                serialize_frontend_field(field)
                for field in fields
            ]
        }

    except Exception:
        db.rollback()
        raise


@router.put("/form")
def save_form(
    payload: FormSaveRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_student_form_builder_access()),
):
    if not user.tenant_id:
        raise HTTPException(
            status_code=403,
            detail="Tenant access required",
        )

    if not payload.fields:
        raise HTTPException(
            status_code=422,
            detail="At least one form field is required",
        )

    try:
        version, section, existing = get_form_for_tenant(
            db,
            user.tenant_id,
            created_by=user.id,
        )

        seen = set()
        normalized = []

        for index, item in enumerate(payload.fields):
            label = (item.label or "").strip()

            if not label:
                raise HTTPException(
                    status_code=422,
                    detail="Field label cannot be empty",
                )

            key = make_key(
                item.name or item.key or label
            )

            if key in seen:
                raise HTTPException(
                    status_code=409,
                    detail=f"Duplicate field name: {key}",
                )

            seen.add(key)

            db_type = FRONTEND_TO_DB_TYPE.get(item.type)

            if not db_type:
                raise HTTPException(
                    status_code=422,
                    detail=f"Unsupported field type: {item.type}",
                )

            normalized.append(
                (item, key, label, db_type, index)
            )

        missing_core_fields = CORE_FIELD_KEYS - seen

        if missing_core_fields:
            raise HTTPException(
                status_code=422,
                detail={
                    "message": (
                        "Full Name, Email and Phone fields "
                        "must remain in the form"
                    ),
                    "missing_fields": sorted(missing_core_fields),
                },
            )

        existing_by_id = {
            field.id: field for field in existing
        }

        existing_by_key = {
            field.key: field for field in existing
        }

        keep_ids = set()

        for item, key, label, db_type, index in normalized:
            is_core = key in CORE_FIELD_KEYS

            field = (
                existing_by_id.get(item.id)
                if item.id
                else None
            )

            if field is None:
                field = existing_by_key.get(key)

            if field is None:
                field = find_inactive_field(
                    db,
                    version.id,
                    key,
                )

            if (
                field is not None
                and field.key in CORE_FIELD_KEYS
                and field.key != key
            ):
                raise HTTPException(
                    status_code=422,
                    detail="Full Name, Email and Phone fields cannot be renamed",
                )

            options = item.options or (
                ["Male", "Female", "Other"]
                if key == "gender"
                else []
            )

            values = {
                "key": key,
                "label": label,
                "field_type": (
                    CORE_FIELD_DB_TYPES[key]
                    if is_core
                    else db_type
                ),
                "placeholder": item.placeholder or label,
                "is_required": (
                    True if is_core else bool(item.required)
                ),
                "sort_order": index,
                "options": options,
                "maps_to_profile_field": (
                    key if key in PROFILE_FIELDS else None
                ),
                "is_active": True,
            }

            if field:
                for attr, value in values.items():
                    setattr(field, attr, value)

                field.section_id = section.id
                keep_ids.add(field.id)

            else:
                db.add(
                    StudentFormField(
                        section_id=section.id,
                        help_text=None,
                        validation={},
                        conditional_rules={},
                        **values,
                    )
                )

        # Soft delete omitted fields.
        for field in existing:
            if field.id not in keep_ids:
                field.is_active = False

        db.commit()

        _, _, saved = get_form_for_tenant(
            db,
            user.tenant_id,
            create=False,
            created_by=user.id,
        )

        return {
            "message": "Form saved successfully",
            "fields": [
                serialize_frontend_field(field)
                for field in saved
            ],
        }

    except HTTPException:
        db.rollback()
        raise

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Field names must be unique",
        )

    except Exception:
        db.rollback()
        raise


@router.post("/fields")
def add_field(
    payload: FormFieldInput,
    db: Session = Depends(get_db),
    user: User = Depends(require_student_form_builder_access()),
):
    if not user.tenant_id:
        raise HTTPException(
            status_code=403,
            detail="Tenant access required",
        )

    version, section, fields = get_form_for_tenant(
        db,
        user.tenant_id,
        created_by=user.id,
    )

    key = make_key(
        payload.name or payload.key or payload.label
    )

    if any(field.key == key for field in fields):
        raise HTTPException(
            status_code=409,
            detail="Field already exists",
        )

    db_type = FRONTEND_TO_DB_TYPE.get(payload.type)

    if not db_type:
        raise HTTPException(
            status_code=422,
            detail="Unsupported field type",
        )

    label = payload.label.strip()

    if not label:
        raise HTTPException(
            status_code=422,
            detail="Field label cannot be empty",
        )

    values = {
        "key": key,
        "label": label,
        "field_type": db_type,
        "placeholder": payload.placeholder or label,
        "help_text": None,
        "is_required": bool(payload.required),
        "sort_order": len(fields),
        "options": payload.options or [],
        "validation": {},
        "conditional_rules": {},
        "maps_to_profile_field": (
            key if key in PROFILE_FIELDS else None
        ),
        "is_active": True,
    }

    field = find_inactive_field(
        db,
        version.id,
        key,
    )

    if field:
        for attr, value in values.items():
            setattr(field, attr, value)

        field.section_id = section.id

    else:
        field = StudentFormField(
            section_id=section.id,
            **values,
        )
        db.add(field)

    try:
        db.commit()
        db.refresh(field)

        return {
            "message": "Field added successfully",
            "field": serialize_frontend_field(field),
        }

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Field already exists",
        )

    except Exception:
        db.rollback()
        raise


@router.delete("/fields/{field_id}")
def delete_field(
    field_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_student_form_builder_access()),
):
    if not user.tenant_id:
        raise HTTPException(
            status_code=403,
            detail="Tenant access required",
        )

    version, section, fields = get_form_for_tenant(
        db,
        user.tenant_id,
        created_by=user.id,
    )

    field = next(
        (item for item in fields if item.id == field_id),
        None,
    )

    if not field:
        raise HTTPException(
            status_code=404,
            detail="Field not found",
        )

    if field.key in CORE_FIELD_KEYS:
        raise HTTPException(
            status_code=400,
            detail="Full Name, Email and Phone fields cannot be deleted",
        )

    field.is_active = False

    try:
        db.commit()

        return {
            "message": "Field deleted successfully"
        }

    except Exception:
        db.rollback()
        raise


# ============================================================
# STUDENT FORM CONFIG
# ============================================================

@router.get("/config")
def get_student_form_config(
    tenant_id: Optional[int] = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_student_form_access()),
):
    resolved_tenant = resolve_tenant_id(
        user,
        tenant_id,
        db,
    )

    try:
        version, section, fields = get_form_for_tenant(
            db,
            resolved_tenant,
            created_by=user.id,
        )

        db.commit()

        return {
            "fields": [
                serialize_frontend_field(field)
                for field in fields
            ]
        }

    except Exception:
        db.rollback()
        raise


# ============================================================
# STUDENT DRAFT APIs
# ============================================================

@router.post("/drafts")
def create_student_draft(
    payload: DraftRequest,
    db: Session = Depends(get_db),
    user: User = Depends(
        require_any_permission(*STUDENT_CREATE_PERMS)
    ),
):
    tenant_id = resolve_tenant_id(
        user,
        payload.tenant_id,
        db,
    )

    version, section, fields = get_form_for_tenant(
        db,
        tenant_id,
        created_by=user.id,
    )

    validate_form_data(
        fields,
        payload.form_data,
    )

    submission = StudentFormSubmission(
        tenant_id=tenant_id,
        form_version_id=version.id,
        created_by=user.id,
        status="draft",
        form_data=payload.form_data,
        profile_completion=completion(
            fields,
            payload.form_data,
        ),
    )

    db.add(submission)

    try:
        db.commit()
        db.refresh(submission)

        return {
            "message": "Student draft saved",
            "submission_id": submission.id,
            "status": submission.status,
            "profile_completion": submission.profile_completion,
        }

    except Exception:
        db.rollback()
        raise


@router.get("/drafts/{submission_id}")
def get_student_draft(
    submission_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(
        require_any_permission(*STUDENT_READ_PERMS)
    ),
):
    submission = get_submission(
        db,
        submission_id,
    )

    if (
        user.tenant_id
        and submission.tenant_id != user.tenant_id
    ):
        raise HTTPException(
            status_code=403,
            detail="Cannot access another tenant's submission",
        )

    return {
        "submission_id": submission.id,
        "form_version_id": submission.form_version_id,
        "status": submission.status,
        "form_data": submission.form_data,
        "profile_completion": submission.profile_completion,
    }


@router.put("/drafts/{submission_id}")
def update_student_draft(
    submission_id: int,
    payload: DraftUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(
        require_any_permission(*STUDENT_UPDATE_PERMS)
    ),
):
    submission = get_submission(
        db,
        submission_id,
    )

    if (
        user.tenant_id
        and submission.tenant_id != user.tenant_id
    ):
        raise HTTPException(
            status_code=403,
            detail="Cannot access another tenant's submission",
        )

    if submission.status != "draft":
        raise HTTPException(
            status_code=400,
            detail="Only draft submissions can be updated",
        )

    fields = get_fields_for_version(
        db,
        submission.form_version_id,
    )

    validate_form_data(
        fields,
        payload.form_data,
    )

    submission.form_data = payload.form_data

    submission.profile_completion = completion(
        fields,
        payload.form_data,
    )

    try:
        db.commit()

        return {
            "message": "Draft updated",
            "submission_id": submission.id,
            "profile_completion": submission.profile_completion,
        }

    except Exception:
        db.rollback()
        raise


# ============================================================
# STUDENT REGISTRATION / SUBMIT
# ============================================================

@router.post("/submit")
def submit_student(
    payload: SubmitRequest,
    db: Session = Depends(get_db),
    user: User = Depends(
        require_any_permission(*STUDENT_SUBMIT_PERMS)
    ),
):
    tenant_id = resolve_tenant_id(
        user,
        payload.tenant_id,
        db,
    )

    version, section, fields = get_form_for_tenant(
        db,
        tenant_id,
        created_by=user.id,
    )

    validate_form_data(
        fields,
        payload.form_data,
        require_required=True,
    )

    data = payload.form_data

    full_name = str(
        data.get("full_name") or ""
    ).strip()

    email = str(
        data.get("email") or ""
    ).strip().lower()

    phone = str(
        data.get("phone") or ""
    ).strip()

    if not full_name or not email or not phone:
        raise HTTPException(
            status_code=422,
            detail=(
                "Full Name, Email and Phone Number are required "
                "to create a student account"
            ),
        )

    if db.query(User).filter(
        User.email == email
    ).first():
        raise HTTPException(
            status_code=409,
            detail="Email already registered",
        )

    if db.query(User).filter(
        User.phone == phone,
        User.tenant_id == tenant_id,
        User.role == "student",
    ).first():
        raise HTTPException(
            status_code=409,
            detail="Phone already registered for this tenant",
        )

    profile_values = {}

    for field in fields:
        target = field.maps_to_profile_field

        if target in PROFILE_FIELDS and field.key in data:
            profile_values[target] = data[field.key]

    for key in PROFILE_FIELDS:
        if key in data and key not in profile_values:
            profile_values[key] = data[key]

    profile_values = convert_profile_values(
        profile_values
    )

    temporary_password = secrets.token_urlsafe(12)

    student_user = User(
        full_name=full_name,
        email=email,
        phone=phone,
        password_hash=hash_password(temporary_password),
        role="student",
        status="active",
        tenant_id=tenant_id,
        is_onboarded=False,
        email_verified=False,
        must_change_password=True,
    )

    try:
        db.add(student_user)
        db.flush()

        profile = StudentProfile(
            tenant_id=tenant_id,
            user_id=student_user.id,
            student_number=(
                f"STU-{tenant_id}-{uuid4().hex[:8].upper()}"
            ),
            **profile_values,
        )

        db.add(profile)

        submission = StudentFormSubmission(
            tenant_id=tenant_id,
            form_version_id=version.id,
            user_id=student_user.id,
            created_by=user.id,
            status="submitted",
            form_data=data,
            profile_completion=completion(
                fields,
                data,
            ),
            submitted_at=datetime.now(timezone.utc),
        )

        db.add(submission)
        db.commit()

        db.refresh(student_user)
        db.refresh(profile)
        db.refresh(submission)

    except IntegrityError:
        db.rollback()

        raise HTTPException(
            status_code=409,
            detail=(
                "Student could not be created because duplicate "
                "or conflicting data already exists"
            ),
        )

    except Exception:
        db.rollback()
        raise

    return {
        "message": "Student registered successfully",
        "student": {
            "user_id": student_user.id,
            "student_number": profile.student_number,
            "full_name": student_user.full_name,
            "email": student_user.email,
            "phone": student_user.phone,
            "tenant_id": tenant_id,
        },
        "submission_id": submission.id,
        "profile_completion": submission.profile_completion,
        "temporary_password": temporary_password,
        "must_change_password": True,
    }
