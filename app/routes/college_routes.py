
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from sqlalchemy import func

from app.db.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.models.college import College, CollegeUser
from app.schemas.college import (
    CollegeCreate,
    CollegeUpdate,
    CollegeStatusUpdate,
    CollegeUserAssign,
    CollegeOut,
)

router = APIRouter(
    prefix="/college",
    tags=["College Profile Management"],
)

SUPER_ADMIN = "super_admin"
ADMIN = "admin"

VALID_PUBLICATION_STATUSES = {
    "draft",
    "published",
    "unpublished",
}


def is_platform_admin(user: User) -> bool:
    return user.role == SUPER_ADMIN


def is_tenant_admin(user: User) -> bool:
    return user.role == ADMIN


def require_tenant_id(user: User, requested_tenant_id: int = None) -> int:
    if is_platform_admin(user):
        if not requested_tenant_id:
            raise HTTPException(
                status_code=400,
                detail="tenant_id is required for super_admin",
            )
        return requested_tenant_id

    if not user.tenant_id:
        raise HTTPException(
            status_code=403,
            detail="Tenant not found for current user",
        )

    return user.tenant_id


def require_admin(user: User):
    if user.role not in {SUPER_ADMIN, ADMIN}:
        raise HTTPException(
            status_code=403,
            detail="Only admin or super_admin can perform this action",
        )


def get_college_or_404(
    db: Session,
    college_id: int,
    user: User,
) -> College:
    if is_platform_admin(user):
        college = (
            db.query(College)
            .filter(College.id == college_id)
            .first()
        )
    else:
        if not user.tenant_id:
            raise HTTPException(403, "Tenant not found for current user")

        college = (
            db.query(College)
            .filter(
                College.id == college_id,
                College.tenant_id == user.tenant_id,
            )
            .first()
        )

    if not college:
        raise HTTPException(status_code=404, detail="College not found")

    # Tenant admin can access every college in their tenant.
    if is_platform_admin(user) or is_tenant_admin(user):
        return college

    # Other staff can access only assigned colleges.
    assignment = (
        db.query(CollegeUser)
        .filter(
            CollegeUser.college_id == college.id,
            CollegeUser.user_id == user.id,
            CollegeUser.tenant_id == college.tenant_id,
        )
        .first()
    )

    if not assignment:
        raise HTTPException(status_code=404, detail="College not found")

    return college


def validate_publication_status(value: str):
    if value not in VALID_PUBLICATION_STATUSES:
        raise HTTPException(
            status_code=422,
            detail=(
                "publication_status must be one of: "
                "draft, published, unpublished"
            ),
        )


# ============================================================
# CREATE COLLEGE
# ============================================================


@router.post(
    "/profile",
    response_model=CollegeOut,
    status_code=status.HTTP_201_CREATED,
)
def create_college(
    payload: CollegeCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Allowed roles to create college profiles
    allowed_roles = {SUPER_ADMIN, ADMIN, "college_portal"}

    if current_user.role not in allowed_roles:
        raise HTTPException(
            status_code=403,
            detail="You are not allowed to create a college profile",
        )

    # Super admin can select tenant.
    # Admin and college_portal always use JWT tenant_id.
    tenant_id = require_tenant_id(
        current_user,
        payload.tenant_id,
    )

    validate_publication_status(payload.publication_status)

    institution_name = payload.institution_name.strip()

    if not institution_name:
        raise HTTPException(
            status_code=422,
            detail="Institution name is required",
        )

    # Duplicate institution name check within same tenant
    existing = (
        db.query(College)
        .filter(
            College.tenant_id == tenant_id,
            func.lower(College.institution_name)
            == institution_name.lower(),
        )
        .first()
    )

    if existing:
        raise HTTPException(
            status_code=409,
            detail="College with this institution name already exists",
        )

    data = payload.model_dump(exclude={"tenant_id"})
    data["institution_name"] = institution_name

    if data.get("college_code"):
        data["college_code"] = data["college_code"].strip().upper()

    college = College(
        tenant_id=tenant_id,
        created_by=current_user.id,
        updated_by=current_user.id,
        **data,
    )

    try:
        db.add(college)
        db.flush()

        # Automatically assign the newly created college
        # to the college_portal user.
        if current_user.role == "college_portal":
            assignment = CollegeUser(
                tenant_id=tenant_id,
                college_id=college.id,
                user_id=current_user.id,
                assigned_by=current_user.id,
            )
            db.add(assignment)

        db.commit()
        db.refresh(college)

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="College could not be created due to duplicate data",
        )

    except Exception:
        db.rollback()
        raise

    return college



# ============================================================
# LIST COLLEGES
# ============================================================

@router.get("/profiles", response_model=list[CollegeOut])
def list_colleges(
    tenant_id: int = Query(default=None, gt=0),
    is_active: bool = Query(default=None),
    publication_status: str = Query(default=None),
    search: str = Query(default=None, min_length=1),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    resolved_tenant_id = require_tenant_id(current_user, tenant_id)

    query = db.query(College).filter(
        College.tenant_id == resolved_tenant_id
    )

    # Non-admin staff see only assigned colleges.
    if current_user.role not in {SUPER_ADMIN, ADMIN}:
        assigned_ids = (
            db.query(CollegeUser.college_id)
            .filter(
                CollegeUser.user_id == current_user.id,
                CollegeUser.tenant_id == resolved_tenant_id,
            )
        )
        query = query.filter(College.id.in_(assigned_ids))

    if is_active is not None:
        query = query.filter(College.is_active == is_active)

    if publication_status:
        validate_publication_status(publication_status)
        query = query.filter(
            College.publication_status == publication_status
        )

    if search:
        query = query.filter(
            College.institution_name.ilike(f"%{search.strip()}%")
        )

    return query.order_by(College.id.desc()).all()


# ============================================================
# GET SINGLE COLLEGE
# ============================================================

@router.get("/profile/{college_id}", response_model=CollegeOut)
def get_college_profile(
    college_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return get_college_or_404(db, college_id, current_user)


# ============================================================
# UPDATE COLLEGE PROFILE
# ============================================================

@router.put("/profile/{college_id}", response_model=CollegeOut)
def update_college_profile(
    college_id: int,
    payload: CollegeUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    college = get_college_or_404(db, college_id, current_user)

    update_data = payload.model_dump(exclude_unset=True)

    if "institution_name" in update_data:
        name = update_data["institution_name"]

        if name is None or not name.strip():
            raise HTTPException(422, "Institution name cannot be empty")

        name = name.strip()

        existing = (
            db.query(College)
            .filter(
                College.tenant_id == college.tenant_id,
                func.lower(College.institution_name) == name.lower(),
                College.id != college.id,
            )
            .first()
        )

        if existing:
            raise HTTPException(
                status_code=409,
                detail="Another college already uses this institution name",
            )

        update_data["institution_name"] = name

    if "college_code" in update_data and update_data["college_code"]:
        update_data["college_code"] = update_data["college_code"].strip().upper()

    # tenant_id, created_by and status are not updateable here.
    for key, value in update_data.items():
        setattr(college, key, value)

    college.updated_by = current_user.id

    try:
        db.commit()
        db.refresh(college)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="College profile update failed",
        )

    return college


# ============================================================
# UPDATE COLLEGE STATUS
# ============================================================

@router.patch("/profile/{college_id}/status", response_model=CollegeOut)
def update_college_status(
    college_id: int,
    payload: CollegeStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    college = get_college_or_404(db, college_id, current_user)

    data = payload.model_dump(exclude_unset=True)

    if not data:
        raise HTTPException(
            status_code=422,
            detail="At least one status field is required",
        )

    if "publication_status" in data and data["publication_status"] is not None:
        validate_publication_status(data["publication_status"])
        college.publication_status = data["publication_status"]

    if "is_active" in data and data["is_active"] is not None:
        college.is_active = data["is_active"]

    college.status_updated_by = current_user.id
    college.updated_by = current_user.id

    db.commit()
    db.refresh(college)

    return college


# ============================================================
# ASSIGN STAFF TO COLLEGE
# ============================================================

@router.post(
    "/profile/{college_id}/users",
    status_code=status.HTTP_201_CREATED,
)
def assign_user_to_college(
    college_id: int,
    payload: CollegeUserAssign,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    require_admin(current_user)

    college = get_college_or_404(db, college_id, current_user)

    target_user = (
        db.query(User)
        .filter(
            User.id == payload.user_id,
            User.tenant_id == college.tenant_id,
            User.status == "active",
        )
        .first()
    )

    if not target_user:
        raise HTTPException(
            status_code=404,
            detail="Active user not found in this college's tenant",
        )

    existing = (
        db.query(CollegeUser)
        .filter(
            CollegeUser.college_id == college.id,
            CollegeUser.user_id == target_user.id,
        )
        .first()
    )

    if existing:
        return {
            "message": "User is already assigned to this college",
            "college_id": college.id,
            "user_id": target_user.id,
        }

    assignment = CollegeUser(
        tenant_id=college.tenant_id,
        college_id=college.id,
        user_id=target_user.id,
        assigned_by=current_user.id,
    )

    db.add(assignment)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="User assignment could not be created",
        )

    return {
        "message": "User assigned to college successfully",
        "college_id": college.id,
        "user_id": target_user.id,
    }


# ============================================================
# REMOVE STAFF FROM COLLEGE
# ============================================================

@router.delete("/profile/{college_id}/users/{user_id}")
def remove_user_from_college(
    college_id: int,
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    require_admin(current_user)

    college = get_college_or_404(db, college_id, current_user)

    assignment = (
        db.query(CollegeUser)
        .filter(
            CollegeUser.college_id == college.id,
            CollegeUser.user_id == user_id,
            CollegeUser.tenant_id == college.tenant_id,
        )
        .first()
    )

    if not assignment:
        raise HTTPException(
            status_code=404,
            detail="College user assignment not found",
        )

    db.delete(assignment)
    db.commit()

    return {"message": "User removed from college successfully"}
