from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.db.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.models.college import College, CollegeUser
from app.models.college_course import CollegeProgram
from app.models.college_academic import CollegeAcademicSession, CollegeIntake
from app.schemas.college_academic import (
    CollegeAcademicSessionCreate,
    CollegeAcademicSessionUpdate,
    CollegeAcademicSessionStatusUpdate,
    CollegeIntakeCreate,
    CollegeIntakeUpdate,
    CollegeIntakeStatusUpdate,
)

router = APIRouter(
    prefix="/college",
    tags=["College Academic Session & Intake Management"],
)


def get_college_access(db: Session, college_id: int, user: User) -> College:
    role = (getattr(user, "role", "") or "").lower()

    if role == "super_admin":
        college = db.query(College).filter(College.id == college_id).first()
    else:
        if not getattr(user, "tenant_id", None):
            raise HTTPException(403, "Tenant not found for current user")
        college = db.query(College).filter(
            College.id == college_id,
            College.tenant_id == user.tenant_id,
        ).first()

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


def get_session_or_404(db: Session, session_id: int, user: User):
    query = db.query(CollegeAcademicSession).filter(
        CollegeAcademicSession.id == session_id
    )
    if getattr(user, "role", "").lower() != "super_admin":
        query = query.filter(
            CollegeAcademicSession.tenant_id == user.tenant_id
        )
    session = query.first()
    if not session:
        raise HTTPException(404, "Academic session not found")
    get_college_access(db, session.college_id, user)
    return session


def get_intake_or_404(db: Session, intake_id: int, user: User):
    query = db.query(CollegeIntake).filter(CollegeIntake.id == intake_id)
    if getattr(user, "role", "").lower() != "super_admin":
        query = query.filter(CollegeIntake.tenant_id == user.tenant_id)
    intake = query.first()
    if not intake:
        raise HTTPException(404, "Intake not found")
    get_college_access(db, intake.college_id, user)
    return intake


def save(db: Session, record):
    try:
        db.commit()
        db.refresh(record)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Duplicate record or invalid related data")
    return record


def intake_dict(record):
    return {
        "id": record.id,
        "tenant_id": record.tenant_id,
        "college_id": record.college_id,
        "academic_session_id": record.academic_session_id,
        "program_id": record.program_id,
        "intake_code": record.intake_code,
        "intake_capacity": record.intake_capacity,
        "reserved_seats": record.reserved_seats,
        "filled_seats": record.filled_seats,
        "available_seats": record.intake_capacity - record.reserved_seats - record.filled_seats,
        "is_active": record.is_active,
        "created_by": record.created_by,
        "updated_by": record.updated_by,
        "created_at": record.created_at,
        "updated_at": record.updated_at,
    }


# ============================================================
# ACADEMIC SESSION APIs
# ============================================================

@router.post("/academic-sessions", status_code=status.HTTP_201_CREATED)
def create_academic_session(
    payload: CollegeAcademicSessionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    college = get_college_access(db, payload.college_id, current_user)
    if not college.is_active:
        raise HTTPException(400, "Cannot create session for an inactive college")

    data = payload.model_dump(exclude={"college_id"})
    session = CollegeAcademicSession(
        tenant_id=college.tenant_id,
        college_id=college.id,
        created_by=current_user.id,
        updated_by=current_user.id,
        **data,
    )
    db.add(session)
    return save(db, session)


@router.get("/academic-sessions")
def list_academic_sessions(
    college_id: int = Query(..., gt=0),
    is_active: bool = None,
    search: str = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    college = get_college_access(db, college_id, current_user)
    query = db.query(CollegeAcademicSession).filter(
        CollegeAcademicSession.tenant_id == college.tenant_id,
        CollegeAcademicSession.college_id == college.id,
    )
    if is_active is not None:
        query = query.filter(CollegeAcademicSession.is_active == is_active)
    if search:
        query = query.filter(CollegeAcademicSession.session_name.ilike(f"%{search.strip()}%"))
    return query.order_by(CollegeAcademicSession.id.desc()).all()


@router.get("/academic-sessions/{session_id}")
def get_academic_session(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = get_session_or_404(db, session_id, current_user)
    return session


@router.put("/academic-sessions/{session_id}")
def update_academic_session(
    session_id: int,
    payload: CollegeAcademicSessionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = get_session_or_404(db, session_id, current_user)
    data = payload.model_dump(exclude_unset=True)

    start_date = data.get("start_date", session.start_date)
    end_date = data.get("end_date", session.end_date)
    if end_date <= start_date:
        raise HTTPException(400, "end_date must be after start_date")

    for start_key, end_key, label in [
        ("admission_start_date", "admission_end_date", "Admission"),
        ("application_start_date", "application_end_date", "Application"),
    ]:
        start = data.get(start_key, getattr(session, start_key))
        end = data.get(end_key, getattr(session, end_key))
        if start and end and end < start:
            raise HTTPException(400, f"{label} end date must be on or after start date")

    for key, value in data.items():
        setattr(session, key, value)
    session.updated_by = current_user.id
    return save(db, session)


@router.patch("/academic-sessions/{session_id}/status")
def update_academic_session_status(
    session_id: int,
    payload: CollegeAcademicSessionStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = get_session_or_404(db, session_id, current_user)
    session.is_active = payload.is_active
    session.updated_by = current_user.id
    return save(db, session)


@router.delete("/academic-sessions/{session_id}")
def delete_academic_session(
    session_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    session = get_session_or_404(db, session_id, current_user)
    has_intakes = db.query(CollegeIntake.id).filter(
        CollegeIntake.academic_session_id == session.id
    ).first()
    if has_intakes:
        raise HTTPException(409, "Session has intake records; deactivate it instead")
    db.delete(session)
    db.commit()
    return {"message": "Academic session deleted successfully"}


# ============================================================
# COLLEGE INTAKE APIs
# ============================================================

@router.post("/intakes", status_code=status.HTTP_201_CREATED)
def create_college_intake(
    payload: CollegeIntakeCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    college = get_college_access(db, payload.college_id, current_user)

    academic_session = db.query(CollegeAcademicSession).filter(
        CollegeAcademicSession.id == payload.academic_session_id,
        CollegeAcademicSession.college_id == college.id,
        CollegeAcademicSession.tenant_id == college.tenant_id,
    ).first()
    if not academic_session:
        raise HTTPException(404, "Academic session not found in this college")
    if not academic_session.is_active:
        raise HTTPException(400, "Cannot add intake to an inactive academic session")

    program = db.query(CollegeProgram).filter(
        CollegeProgram.id == payload.program_id,
        CollegeProgram.college_id == college.id,
        CollegeProgram.tenant_id == college.tenant_id,
    ).first()
    if not program:
        raise HTTPException(404, "Program not found in this college")
    if not program.is_active:
        raise HTTPException(400, "Cannot add intake for an inactive program")

    data = payload.model_dump(exclude={"college_id"})
    intake = CollegeIntake(
        tenant_id=college.tenant_id,
        college_id=college.id,
        created_by=current_user.id,
        updated_by=current_user.id,
        **data,
    )
    db.add(intake)
    saved = save(db, intake)
    return intake_dict(saved)


@router.get("/intakes")
def list_college_intakes(
    college_id: int = Query(..., gt=0),
    academic_session_id: int = Query(None, gt=0),
    program_id: int = Query(None, gt=0),
    is_active: bool = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    college = get_college_access(db, college_id, current_user)
    query = db.query(CollegeIntake).filter(
        CollegeIntake.tenant_id == college.tenant_id,
        CollegeIntake.college_id == college.id,
    )
    if academic_session_id is not None:
        query = query.filter(CollegeIntake.academic_session_id == academic_session_id)
    if program_id is not None:
        query = query.filter(CollegeIntake.program_id == program_id)
    if is_active is not None:
        query = query.filter(CollegeIntake.is_active == is_active)
    records = query.order_by(CollegeIntake.id.desc()).all()
    return [intake_dict(item) for item in records]


@router.get("/intakes/{intake_id}")
def get_college_intake(
    intake_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return intake_dict(get_intake_or_404(db, intake_id, current_user))


@router.put("/intakes/{intake_id}")
def update_college_intake(
    intake_id: int,
    payload: CollegeIntakeUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    intake = get_intake_or_404(db, intake_id, current_user)
    data = payload.model_dump(exclude_unset=True)

    capacity = data.get("intake_capacity", intake.intake_capacity)
    reserved = data.get("reserved_seats", intake.reserved_seats)
    filled = data.get("filled_seats", intake.filled_seats)
    if reserved + filled > capacity:
        raise HTTPException(400, "Reserved seats + filled seats cannot exceed intake capacity")

    for key, value in data.items():
        setattr(intake, key, value)
    intake.updated_by = current_user.id
    saved = save(db, intake)
    return intake_dict(saved)


@router.patch("/intakes/{intake_id}/status")
def update_college_intake_status(
    intake_id: int,
    payload: CollegeIntakeStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    intake = get_intake_or_404(db, intake_id, current_user)
    intake.is_active = payload.is_active
    intake.updated_by = current_user.id
    saved = save(db, intake)
    return intake_dict(saved)


@router.delete("/intakes/{intake_id}")
def delete_college_intake(
    intake_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    intake = get_intake_or_404(db, intake_id, current_user)
    db.delete(intake)
    db.commit()
    return {"message": "College intake deleted successfully"}
