
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from sqlalchemy import or_

from app.db.database import get_db
from app.core.deps import get_current_user

from app.models.user import User
from app.models.college import College, CollegeUser, Campus
from app.models.college_course import CollegeProgram

from app.schemas.college_course import (
    CollegeProgramCreate,
    CollegeProgramUpdate,
    CollegeProgramStatusUpdate,
    CollegeProgramPublishUpdate,
)

router = APIRouter(
    prefix="/college",
    tags=["College Course & Program Management"],
)


def get_college_access(db: Session, college_id: int, user: User):
    college = db.query(College).filter(
        College.id == college_id
    ).first()

    if not college:
        raise HTTPException(404, "College not found")

    role = (getattr(user, "role", "") or "").lower()

    if role == "super_admin":
        return college

    if getattr(user, "tenant_id", None) != college.tenant_id:
        raise HTTPException(404, "College not found")

    if role == "admin":
        return college

    assignment = db.query(CollegeUser).filter(
        CollegeUser.college_id == college.id,
        CollegeUser.user_id == user.id,
        CollegeUser.tenant_id == college.tenant_id,
    ).first()

    if not assignment:
        raise HTTPException(404, "College not found")

    return college


def verify_campus(
    db: Session,
    campus_id: int,
    college: College,
):
    campus = db.query(Campus).filter(
        Campus.id == campus_id,
        Campus.college_id == college.id,
        Campus.tenant_id == college.tenant_id,
    ).first()

    if not campus:
        raise HTTPException(
            status_code=404,
            detail="Campus not found in this college",
        )

    if not campus.is_active:
        raise HTTPException(
            status_code=400,
            detail="Cannot assign program to an inactive campus",
        )

    return campus


def get_program_access(
    db: Session,
    program_id: int,
    user: User,
):
    program = db.query(CollegeProgram).filter(
        CollegeProgram.id == program_id
    ).first()

    if not program:
        raise HTTPException(404, "Program not found")

    college = get_college_access(db, program.college_id, user)

    return program, college


def commit_program(db: Session, program: CollegeProgram):
    try:
        db.commit()
        db.refresh(program)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Duplicate program code or invalid related data",
        )

    return program


# ============================================================
# CREATE PROGRAM
# ============================================================

@router.post(
    "/programs",
    status_code=status.HTTP_201_CREATED,
)
def create_program(
    payload: CollegeProgramCreate,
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
            status_code=400,
            detail="Cannot create program for an inactive college",
        )

    if payload.campus_id is not None:
        verify_campus(db, payload.campus_id, college)

    if payload.program_code:
        duplicate = db.query(CollegeProgram).filter(
            CollegeProgram.college_id == college.id,
            CollegeProgram.program_code == payload.program_code,
        ).first()

        if duplicate:
            raise HTTPException(
                status_code=409,
                detail="Program code already exists in this college",
            )

    data = payload.model_dump(exclude={"college_id"})

    program = CollegeProgram(
        tenant_id=college.tenant_id,
        college_id=college.id,
        created_by=current_user.id,
        updated_by=current_user.id,
        **data,
    )

    db.add(program)
    return commit_program(db, program)


# ============================================================
# LIST PROGRAMS
# ============================================================

@router.get("/programs")
def list_programs(
    college_id: int = Query(..., gt=0),
    campus_id: int = Query(None, gt=0),
    program_type: str = None,
    category: str = None,
    is_active: bool = None,
    is_published: bool = None,
    search: str = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    college = get_college_access(
        db,
        college_id,
        current_user,
    )

    query = db.query(CollegeProgram).filter(
        CollegeProgram.tenant_id == college.tenant_id,
        CollegeProgram.college_id == college.id,
    )

    if campus_id is not None:
        verify_campus(db, campus_id, college)
        query = query.filter(
            CollegeProgram.campus_id == campus_id
        )

    if program_type:
        query = query.filter(
            CollegeProgram.program_type == program_type
        )

    if category:
        query = query.filter(
            CollegeProgram.category.ilike(category)
        )

    if is_active is not None:
        query = query.filter(
            CollegeProgram.is_active == is_active
        )

    if is_published is not None:
        query = query.filter(
            CollegeProgram.is_published == is_published
        )

    if search:
        term = f"%{search.strip()}%"
        query = query.filter(
            or_(
                CollegeProgram.program_name.ilike(term),
                CollegeProgram.program_code.ilike(term),
                CollegeProgram.category.ilike(term),
            )
        )

    return query.order_by(CollegeProgram.id.desc()).all()


# ============================================================
# GET SINGLE PROGRAM
# ============================================================

@router.get("/programs/{program_id}")
def get_program(
    program_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    program, _ = get_program_access(
        db,
        program_id,
        current_user,
    )
    return program


# ============================================================
# UPDATE PROGRAM
# ============================================================

@router.put("/programs/{program_id}")
def update_program(
    program_id: int,
    payload: CollegeProgramUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    program, college = get_program_access(
        db,
        program_id,
        current_user,
    )

    data = payload.model_dump(exclude_unset=True)

    if "campus_id" in data and data["campus_id"] is not None:
        verify_campus(db, data["campus_id"], college)

    new_code = data.get("program_code", program.program_code)

    if new_code:
        duplicate = db.query(CollegeProgram).filter(
            CollegeProgram.college_id == program.college_id,
            CollegeProgram.program_code == new_code,
            CollegeProgram.id != program.id,
        ).first()

        if duplicate:
            raise HTTPException(
                status_code=409,
                detail="Program code already exists in this college",
            )

    for key, value in data.items():
        setattr(program, key, value)

    program.updated_by = current_user.id

    return commit_program(db, program)


# ============================================================
# ACTIVATE / DEACTIVATE
# ============================================================

@router.patch("/programs/{program_id}/status")
def update_program_status(
    program_id: int,
    payload: CollegeProgramStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    program, _ = get_program_access(
        db,
        program_id,
        current_user,
    )

    program.is_active = payload.is_active
    program.updated_by = current_user.id

    return commit_program(db, program)


# ============================================================
# PUBLISH / UNPUBLISH
# ============================================================

@router.patch("/programs/{program_id}/publish")
def update_program_publish_status(
    program_id: int,
    payload: CollegeProgramPublishUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    program, _ = get_program_access(
        db,
        program_id,
        current_user,
    )

    if payload.is_published and not program.is_active:
        raise HTTPException(
            status_code=400,
            detail="Inactive program cannot be published",
        )

    program.is_published = payload.is_published
    program.updated_by = current_user.id

    return commit_program(db, program)


# ============================================================
# SOFT DELETE
# ============================================================

@router.delete("/programs/{program_id}")
def delete_program(
    program_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    program, _ = get_program_access(
        db,
        program_id,
        current_user,
    )

    program.is_active = False
    program.is_published = False
    program.application_visible = False
    program.updated_by = current_user.id

    commit_program(db, program)

    return {
        "message": "Program deactivated successfully",
        "program_id": program.id,
    }
