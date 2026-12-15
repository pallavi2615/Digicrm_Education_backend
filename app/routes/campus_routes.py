
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from sqlalchemy import func

from app.db.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.models.college import College, CollegeUser, Campus
from app.schemas.college import (
    CampusCreate,
    CampusUpdate,
    CampusStatusUpdate,
    CampusOut,
)

router = APIRouter(
    prefix="/college",
    tags=["Campus Management"],
)

SUPER_ADMIN = "super_admin"
ADMIN = "admin"


def is_platform_admin(user: User) -> bool:
    return user.role == SUPER_ADMIN


def is_tenant_admin(user: User) -> bool:
    return user.role == ADMIN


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
            raise HTTPException(
                status_code=403,
                detail="Tenant not found for current user",
            )

        college = (
            db.query(College)
            .filter(
                College.id == college_id,
                College.tenant_id == user.tenant_id,
            )
            .first()
        )

    if not college:
        raise HTTPException(
            status_code=404,
            detail="College not found",
        )

    # Super admin and tenant admin can access all colleges
    # within their allowed scope.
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
        raise HTTPException(
            status_code=404,
            detail="College not found",
        )

    return college


def get_campus_or_404(
    db: Session,
    campus_id: int,
    user: User,
) -> Campus:
    query = db.query(Campus).filter(
        Campus.id == campus_id
    )

    if not is_platform_admin(user):
        if not user.tenant_id:
            raise HTTPException(
                status_code=403,
                detail="Tenant not found for current user",
            )

        query = query.filter(
            Campus.tenant_id == user.tenant_id
        )

    campus = query.first()

    if not campus:
        raise HTTPException(
            status_code=404,
            detail="Campus not found",
        )

    # Reuse CollegeUser assignment validation.
    get_college_or_404(
        db=db,
        college_id=campus.college_id,
        user=user,
    )

    return campus


def normalize_campus_code(value):
    if value is None:
        return None

    value = value.strip().upper()
    return value or None


def check_duplicate_campus(
    db: Session,
    college_id: int,
    campus_name: str,
    campus_code: str = None,
    exclude_id: int = None,
):
    name_query = db.query(Campus).filter(
        Campus.college_id == college_id,
        func.lower(Campus.campus_name) == campus_name.lower(),
    )

    if exclude_id is not None:
        name_query = name_query.filter(
            Campus.id != exclude_id
        )

    if name_query.first():
        raise HTTPException(
            status_code=409,
            detail="Campus with this name already exists in this college",
        )

    if campus_code:
        code_query = db.query(Campus).filter(
            Campus.college_id == college_id,
            func.lower(Campus.campus_code) == campus_code.lower(),
        )

        if exclude_id is not None:
            code_query = code_query.filter(
                Campus.id != exclude_id
            )

        if code_query.first():
            raise HTTPException(
                status_code=409,
                detail="Campus code already exists in this college",
            )


# ============================================================
# CREATE CAMPUS
# ============================================================

@router.post(
    "/campuses",
    response_model=CampusOut,
    status_code=status.HTTP_201_CREATED,
)
def create_campus(
    payload: CampusCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Validate college access and derive tenant_id from College.
    college = get_college_or_404(
        db,
        payload.college_id,
        current_user,
    )

    if not college.is_active:
        raise HTTPException(
            status_code=400,
            detail="Cannot create campus under an inactive college",
        )

    campus_name = payload.campus_name.strip()

    if not campus_name:
        raise HTTPException(
            status_code=422,
            detail="Campus name is required",
        )

    campus_code = normalize_campus_code(
        payload.campus_code
    )

    check_duplicate_campus(
        db=db,
        college_id=college.id,
        campus_name=campus_name,
        campus_code=campus_code,
    )

    data = payload.model_dump(
        exclude={"college_id"},
    )

    data["campus_name"] = campus_name
    data["campus_code"] = campus_code

    campus = Campus(
        tenant_id=college.tenant_id,
        college_id=college.id,
        created_by=current_user.id,
        updated_by=current_user.id,
        **data,
    )

    try:
        db.add(campus)
        db.commit()
        db.refresh(campus)

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Campus could not be created due to duplicate data",
        )

    return campus


# ============================================================
# LIST CAMPUSES
# ============================================================

@router.get(
    "/campuses",
    response_model=list[CampusOut],
)
def list_campuses(
    college_id: int = Query(gt=0),
    is_active: bool = Query(default=None),
    search: str = Query(default=None, min_length=1),
    campus_type: str = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # This also validates tenant and CollegeUser assignment.
    college = get_college_or_404(
        db,
        college_id,
        current_user,
    )

    query = db.query(Campus).filter(
        Campus.college_id == college.id,
        Campus.tenant_id == college.tenant_id,
    )

    if is_active is not None:
        query = query.filter(
            Campus.is_active == is_active
        )

    if campus_type:
        query = query.filter(
            func.lower(Campus.campus_type)
            == campus_type.strip().lower()
        )

    if search:
        search_term = f"%{search.strip()}%"

        query = query.filter(
            Campus.campus_name.ilike(search_term)
            | Campus.campus_code.ilike(search_term)
            | Campus.city.ilike(search_term)
            | Campus.state.ilike(search_term)
        )

    return query.order_by(
        Campus.id.desc()
    ).all()


# ============================================================
# GET SINGLE CAMPUS
# ============================================================

@router.get(
    "/campuses/{campus_id}",
    response_model=CampusOut,
)
def get_campus(
    campus_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return get_campus_or_404(
        db,
        campus_id,
        current_user,
    )


# ============================================================
# UPDATE CAMPUS
# ============================================================

@router.put(
    "/campuses/{campus_id}",
    response_model=CampusOut,
)
def update_campus(
    campus_id: int,
    payload: CampusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    campus = get_campus_or_404(
        db,
        campus_id,
        current_user,
    )

    update_data = payload.model_dump(
        exclude_unset=True,
    )

    if not update_data:
        raise HTTPException(
            status_code=422,
            detail="At least one field is required for update",
        )

    if "campus_name" in update_data:
        name = update_data["campus_name"]

        if name is None or not name.strip():
            raise HTTPException(
                status_code=422,
                detail="Campus name cannot be empty",
            )

        update_data["campus_name"] = name.strip()

    if "campus_code" in update_data:
        update_data["campus_code"] = normalize_campus_code(
            update_data["campus_code"]
        )

    check_duplicate_campus(
        db=db,
        college_id=campus.college_id,
        campus_name=update_data.get(
            "campus_name",
            campus.campus_name,
        ),
        campus_code=update_data.get(
            "campus_code",
            campus.campus_code,
        ),
        exclude_id=campus.id,
    )

    # tenant_id, college_id and created_by cannot be changed.
    for key, value in update_data.items():
        setattr(campus, key, value)

    campus.updated_by = current_user.id

    try:
        db.commit()
        db.refresh(campus)

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Campus update failed due to duplicate data",
        )

    return campus


# ============================================================
# UPDATE CAMPUS STATUS
# ============================================================

@router.patch(
    "/campuses/{campus_id}/status",
    response_model=CampusOut,
)
def update_campus_status(
    campus_id: int,
    payload: CampusStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    campus = get_campus_or_404(
        db,
        campus_id,
        current_user,
    )

    campus.is_active = payload.is_active
    campus.updated_by = current_user.id

    db.commit()
    db.refresh(campus)

    return campus


# ============================================================
# DELETE CAMPUS (SOFT DELETE)
# ============================================================

@router.delete(
    "/campuses/{campus_id}",
)
def delete_campus(
    campus_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    campus = get_campus_or_404(
        db,
        campus_id,
        current_user,
    )

    if not campus.is_active:
        return {
            "message": "Campus is already inactive",
            "campus_id": campus.id,
            "is_active": False,
        }

    campus.is_active = False
    campus.updated_by = current_user.id

    db.commit()

    return {
        "message": "Campus deactivated successfully",
        "campus_id": campus.id,
        "is_active": False,
    }
