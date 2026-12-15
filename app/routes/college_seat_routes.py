
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.db.database import get_db
from app.core.deps import get_current_user

from app.models.user import User
from app.models.college import College, CollegeUser
from app.models.college_course import CollegeProgram
from app.models.college_academic import CollegeAcademicSession
from app.models.college_seat import CollegeSeatMatrix

from app.schemas.college_seat import (
    CollegeSeatMatrixCreate,
    CollegeSeatMatrixUpdate,
    CollegeSeatStatusUpdate,
    CollegeSeatAllocationRequest,
)

router = APIRouter(
    prefix="/college",
    tags=["College Seat Management"],
)


# ============================================================
# ACCESS HELPERS
# ============================================================

def get_college_access(
    db: Session,
    college_id: int,
    user: User,
):
    role = (getattr(user, "role", "") or "").lower()

    query = db.query(College).filter(
        College.id == college_id
    )

    if role != "super_admin":
        if not getattr(user, "tenant_id", None):
            raise HTTPException(403, "Tenant not found")

        query = query.filter(
            College.tenant_id == user.tenant_id
        )

    college = query.first()

    if not college:
        raise HTTPException(404, "College not found")

    if role in {"super_admin", "admin"}:
        return college

    assignment = db.query(CollegeUser).filter(
        CollegeUser.college_id == college.id,
        CollegeUser.user_id == user.id,
        CollegeUser.tenant_id == college.tenant_id,
    ).first()

    if not assignment:
        raise HTTPException(404, "College not found")

    return college


def get_seat_matrix(
    db: Session,
    matrix_id: int,
    user: User,
):
    query = db.query(CollegeSeatMatrix).filter(
        CollegeSeatMatrix.id == matrix_id
    )

    if (getattr(user, "role", "") or "").lower() != "super_admin":
        query = query.filter(
            CollegeSeatMatrix.tenant_id == user.tenant_id
        )

    matrix = query.first()

    if not matrix:
        raise HTTPException(404, "Seat matrix not found")

    get_college_access(
        db,
        matrix.college_id,
        user,
    )

    return matrix


def seat_response(matrix: CollegeSeatMatrix):
    available = (
        matrix.total_seats
        - matrix.reserved_seats
        - matrix.allocated_seats
    )

    return {
        "id": matrix.id,
        "tenant_id": matrix.tenant_id,
        "college_id": matrix.college_id,
        "academic_session_id": matrix.academic_session_id,
        "program_id": matrix.program_id,
        "category": matrix.category,
        "quota": matrix.quota,
        "gender": matrix.gender,
        "total_seats": matrix.total_seats,
        "reserved_seats": matrix.reserved_seats,
        "allocated_seats": matrix.allocated_seats,
        "available_seats": available,
        "is_active": matrix.is_active,
        "created_by": matrix.created_by,
        "updated_by": matrix.updated_by,
        "created_at": matrix.created_at,
        "updated_at": matrix.updated_at,
    }


def commit_matrix(
    db: Session,
    matrix: CollegeSeatMatrix,
):
    try:
        db.commit()
        db.refresh(matrix)

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Duplicate seat matrix combination or invalid related data",
        )

    return matrix


# ============================================================
# CREATE SEAT MATRIX
# ============================================================

@router.post(
    "/seat-matrices",
    status_code=status.HTTP_201_CREATED,
)
def create_seat_matrix(
    payload: CollegeSeatMatrixCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    college = get_college_access(
        db,
        payload.college_id,
        current_user,
    )

    if not college.is_active:
        raise HTTPException(
            400,
            "Cannot create seat matrix for inactive college",
        )

    academic_session = db.query(CollegeAcademicSession).filter(
        CollegeAcademicSession.id == payload.academic_session_id,
        CollegeAcademicSession.college_id == college.id,
        CollegeAcademicSession.tenant_id == college.tenant_id,
    ).first()

    if not academic_session:
        raise HTTPException(
            404,
            "Academic session not found in this college",
        )

    if not academic_session.is_active:
        raise HTTPException(
            400,
            "Cannot create seat matrix for inactive academic session",
        )

    program = db.query(CollegeProgram).filter(
        CollegeProgram.id == payload.program_id,
        CollegeProgram.college_id == college.id,
        CollegeProgram.tenant_id == college.tenant_id,
    ).first()

    if not program:
        raise HTTPException(
            404,
            "Program not found in this college",
        )

    if not program.is_active:
        raise HTTPException(
            400,
            "Cannot create seat matrix for inactive program",
        )

    data = payload.model_dump(exclude={"college_id"})

    matrix = CollegeSeatMatrix(
        tenant_id=college.tenant_id,
        college_id=college.id,
        created_by=current_user.id,
        updated_by=current_user.id,
        **data,
    )

    db.add(matrix)

    saved = commit_matrix(db, matrix)

    return seat_response(saved)


# ============================================================
# LIST SEAT MATRICES
# ============================================================

@router.get("/seat-matrices")
def list_seat_matrices(
    college_id: int = Query(..., gt=0),
    academic_session_id: int = Query(None, gt=0),
    program_id: int = Query(None, gt=0),
    category: str = None,
    quota: str = None,
    gender: str = None,
    is_active: bool = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    college = get_college_access(
        db,
        college_id,
        current_user,
    )

    query = db.query(CollegeSeatMatrix).filter(
        CollegeSeatMatrix.tenant_id == college.tenant_id,
        CollegeSeatMatrix.college_id == college.id,
    )

    if academic_session_id is not None:
        query = query.filter(
            CollegeSeatMatrix.academic_session_id
            == academic_session_id
        )

    if program_id is not None:
        query = query.filter(
            CollegeSeatMatrix.program_id == program_id
        )

    if category:
        query = query.filter(
            CollegeSeatMatrix.category == category
        )

    if quota:
        query = query.filter(
            CollegeSeatMatrix.quota == quota
        )

    if gender:
        query = query.filter(
            CollegeSeatMatrix.gender == gender
        )

    if is_active is not None:
        query = query.filter(
            CollegeSeatMatrix.is_active == is_active
        )

    records = query.order_by(
        CollegeSeatMatrix.id.desc()
    ).all()

    return [seat_response(item) for item in records]


# ============================================================
# GET SINGLE SEAT MATRIX
# ============================================================

@router.get("/seat-matrices/{matrix_id}")
def get_seat_matrix_details(
    matrix_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    matrix = get_seat_matrix(
        db,
        matrix_id,
        current_user,
    )

    return seat_response(matrix)


# ============================================================
# UPDATE SEAT MATRIX
# ============================================================

@router.put("/seat-matrices/{matrix_id}")
def update_seat_matrix(
    matrix_id: int,
    payload: CollegeSeatMatrixUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    matrix = get_seat_matrix(
        db,
        matrix_id,
        current_user,
    )

    data = payload.model_dump(exclude_unset=True)

    total = data.get("total_seats", matrix.total_seats)
    reserved = data.get("reserved_seats", matrix.reserved_seats)

    if reserved + matrix.allocated_seats > total:
        raise HTTPException(
            400,
            "Reserved seats + allocated seats cannot exceed total seats",
        )

    new_category = data.get("category", matrix.category)
    new_quota = data.get("quota", matrix.quota)
    new_gender = data.get("gender", matrix.gender)

    duplicate = db.query(CollegeSeatMatrix).filter(
        CollegeSeatMatrix.academic_session_id
        == matrix.academic_session_id,
        CollegeSeatMatrix.program_id == matrix.program_id,
        CollegeSeatMatrix.category == new_category,
        CollegeSeatMatrix.quota == new_quota,
        CollegeSeatMatrix.gender == new_gender,
        CollegeSeatMatrix.id != matrix.id,
    ).first()

    if duplicate:
        raise HTTPException(
            409,
            "This seat matrix combination already exists",
        )

    for key, value in data.items():
        setattr(matrix, key, value)

    matrix.updated_by = current_user.id

    saved = commit_matrix(db, matrix)

    return seat_response(saved)


# ============================================================
# ACTIVATE / DEACTIVATE
# ============================================================

@router.patch("/seat-matrices/{matrix_id}/status")
def update_seat_matrix_status(
    matrix_id: int,
    payload: CollegeSeatStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    matrix = get_seat_matrix(
        db,
        matrix_id,
        current_user,
    )

    matrix.is_active = payload.is_active
    matrix.updated_by = current_user.id

    saved = commit_matrix(db, matrix)

    return seat_response(saved)


# ============================================================
# ALLOCATE / RELEASE SEATS
# ============================================================

@router.post("/seat-matrices/{matrix_id}/allocation")
def manage_seat_allocation(
    matrix_id: int,
    payload: CollegeSeatAllocationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Lock row to avoid simultaneous allocation conflicts.
    query = db.query(CollegeSeatMatrix).filter(
        CollegeSeatMatrix.id == matrix_id
    )

    if (getattr(current_user, "role", "") or "").lower() != "super_admin":
        query = query.filter(
            CollegeSeatMatrix.tenant_id == current_user.tenant_id
        )

    matrix = query.with_for_update().first()

    if not matrix:
        raise HTTPException(404, "Seat matrix not found")

    get_college_access(
        db,
        matrix.college_id,
        current_user,
    )

    if not matrix.is_active:
        raise HTTPException(
            400,
            "Cannot allocate seats from an inactive seat matrix",
        )

    if payload.action == "allocate":
        available = (
            matrix.total_seats
            - matrix.reserved_seats
            - matrix.allocated_seats
        )

        if payload.seats > available:
            raise HTTPException(
                400,
                f"Only {available} seats are available",
            )

        matrix.allocated_seats += payload.seats

    elif payload.action == "release":
        if payload.seats > matrix.allocated_seats:
            raise HTTPException(
                400,
                "Release seats cannot exceed allocated seats",
            )

        matrix.allocated_seats -= payload.seats

    matrix.updated_by = current_user.id

    saved = commit_matrix(db, matrix)

    return {
        "message": (
            "Seats allocated successfully"
            if payload.action == "allocate"
            else "Seats released successfully"
        ),
        "action": payload.action,
        "seats_processed": payload.seats,
        "seat_matrix": seat_response(saved),
    }


# ============================================================
# SOFT DELETE
# ============================================================

@router.delete("/seat-matrices/{matrix_id}")
def delete_seat_matrix(
    matrix_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    matrix = get_seat_matrix(
        db,
        matrix_id,
        current_user,
    )

    if matrix.allocated_seats > 0:
        raise HTTPException(
            409,
            "Cannot deactivate seat matrix with allocated seats. Release seats first.",
        )

    matrix.is_active = False
    matrix.updated_by = current_user.id

    commit_matrix(db, matrix)

    return {
        "message": "Seat matrix deactivated successfully",
        "id": matrix.id,
        "is_active": matrix.is_active,
    }
