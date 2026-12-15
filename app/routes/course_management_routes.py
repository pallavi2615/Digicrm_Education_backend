from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.db.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.models.education import EduCourse, EduBranch, EduBatch
from app.models.course_management import (
    EduAcademicYear,
    EduSemester,
    EduCourseSeat,
)
from app.schemas.course_management import (
    CourseCreate,
    CourseUpdate,
    AcademicYearCreate,
    SemesterCreate,
    SeatCreate,
)

router = APIRouter(
    prefix="/course-management",
    tags=["Course and Program Management"],
)


def tenant_id_of(user: User) -> int:
    tenant_id = getattr(user, "tenant_id", None)
    if tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tenant not found for current user",
        )
    return tenant_id


def get_owned(db: Session, model, record_id: int, tenant_id: int):
    record = (
        db.query(model)
        .filter(model.id == record_id, model.tenant_id == tenant_id)
        .first()
    )
    if not record:
        raise HTTPException(status_code=404, detail="Record not found")
    return record


def create_record(db: Session, model, tenant_id: int, payload):
    data = payload.model_dump()
    record = model(tenant_id=tenant_id, **data)
    db.add(record)
    try:
        db.commit()
        db.refresh(record)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Duplicate or invalid related record",
        )
    return record


def list_records(db: Session, model, tenant_id: int, **filters):
    query = db.query(model).filter(model.tenant_id == tenant_id)
    for key, value in filters.items():
        if value is not None:
            query = query.filter(getattr(model, key) == value)
    return query.order_by(model.id.desc()).all()


def delete_record(db: Session, model, record_id: int, tenant_id: int):
    record = get_owned(db, model, record_id, tenant_id)
    db.delete(record)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This record is in use and cannot be deleted",
        )
    return {"message": "Record deleted successfully"}


def verify_course(db: Session, course_id: int, tenant_id: int):
    course = (
        db.query(EduCourse)
        .filter(
            EduCourse.id == course_id,
            EduCourse.tenant_id == tenant_id,
        )
        .first()
    )
    if not course:
        raise HTTPException(status_code=404, detail="Course not found")
    return course


# ============================================================
# COURSE MASTER
# ============================================================


@router.post("/courses", status_code=status.HTTP_201_CREATED)
def create_course(
    payload: CourseCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    tenant_id = tenant_id_of(current_user)

    course_data = payload.model_dump()
    course_data["code"] = course_data["code"].strip().upper()

    existing = db.query(EduCourse).filter(
        EduCourse.tenant_id == tenant_id,
        EduCourse.code.ilike(course_data["code"])
    ).first()

    if existing:
        raise HTTPException(
            status_code=409,
            detail="Course code already exists"
        )

    course = EduCourse(
        tenant_id=tenant_id,
        **course_data
    )

    db.add(course)

    try:
        db.commit()
        db.refresh(course)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Course could not be created"
        )

    return course

@router.get("/courses")
def list_courses(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return list_records(db, EduCourse, tenant_id_of(current_user))


@router.get("/courses/{course_id}")
def get_course(
    course_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return get_owned(db, EduCourse, course_id, tenant_id_of(current_user))


@router.patch("/courses/{course_id}")
def update_course(
    course_id: int,
    payload: CourseUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    tenant_id = tenant_id_of(current_user)
    course = get_owned(db, EduCourse, course_id, tenant_id)

    update_data = payload.model_dump(exclude_unset=True)

    if "code" in update_data and update_data["code"] is not None:
        update_data["code"] = update_data["code"].strip().upper()

        existing = db.query(EduCourse).filter(
            EduCourse.tenant_id == tenant_id,
            EduCourse.code.ilike(update_data["code"]),
            EduCourse.id != course_id
        ).first()

        if existing:
            raise HTTPException(
                status_code=409,
                detail="Course code already exists"
            )

    for key, value in update_data.items():
        setattr(course, key, value)

    try:
        db.commit()
        db.refresh(course)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Course update failed"
        )

    return course
@router.delete("/courses/{course_id}")
def delete_course(
    course_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return delete_record(db, EduCourse, course_id, tenant_id_of(current_user))


# ============================================================
# ACADEMIC YEARS
# ============================================================


@router.post("/academic-years", status_code=status.HTTP_201_CREATED)
def create_academic_year(
    payload: AcademicYearCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if payload.end_date <= payload.start_date:
        raise HTTPException(
            status_code=400,
            detail="End date must be after start date",
        )

    tenant_id = tenant_id_of(current_user)

    try:
        if payload.is_current:
            db.query(EduAcademicYear).filter(
                EduAcademicYear.tenant_id == tenant_id
            ).update({"is_current": False})

        return create_record(db, EduAcademicYear, tenant_id, payload)
    except Exception:
        db.rollback()
        raise


@router.get("/academic-years")
def list_academic_years(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return list_records(db, EduAcademicYear, tenant_id_of(current_user))


@router.delete("/academic-years/{academic_year_id}")
def delete_academic_year(
    academic_year_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return delete_record(
        db,
        EduAcademicYear,
        academic_year_id,
        tenant_id_of(current_user),
    )


# ============================================================
# SEMESTERS
# ============================================================


@router.post("/semesters", status_code=status.HTTP_201_CREATED)
def create_semester(
    payload: SemesterCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    tenant_id = tenant_id_of(current_user)
    verify_course(db, payload.course_id, tenant_id)
    get_owned(db, EduAcademicYear, payload.academic_year_id, tenant_id)

    if payload.start_date and payload.end_date and payload.end_date <= payload.start_date:
        raise HTTPException(
            status_code=400,
            detail="Semester end date must be after start date",
        )

    return create_record(db, EduSemester, tenant_id, payload)


@router.get("/semesters")
def list_semesters(
    course_id: int = None,
    academic_year_id: int = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return list_records(
        db,
        EduSemester,
        tenant_id_of(current_user),
        course_id=course_id,
        academic_year_id=academic_year_id,
    )


@router.delete("/semesters/{semester_id}")
def delete_semester(
    semester_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return delete_record(
        db,
        EduSemester,
        semester_id,
        tenant_id_of(current_user),
    )


# ============================================================
# SEAT MANAGEMENT
# ============================================================


@router.post("/seats", status_code=status.HTTP_201_CREATED)
def create_course_seats(
    payload: SeatCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    tenant_id = tenant_id_of(current_user)
    verify_course(db, payload.course_id, tenant_id)

    if payload.branch_id is not None:
        get_owned(db, EduBranch, payload.branch_id, tenant_id)

    if payload.academic_year_id is not None:
        get_owned(db, EduAcademicYear, payload.academic_year_id, tenant_id)

    if payload.reserved_seats + payload.filled_seats > payload.intake_capacity:
        raise HTTPException(
            status_code=400,
            detail="Reserved seats + filled seats cannot exceed intake capacity",
        )

    return create_record(db, EduCourseSeat, tenant_id, payload)


@router.get("/seats")
def list_course_seats(
    course_id: int = None,
    academic_year_id: int = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rows = list_records(
        db,
        EduCourseSeat,
        tenant_id_of(current_user),
        course_id=course_id,
        academic_year_id=academic_year_id,
    )

    return [
        {
            "id": row.id,
            "course_id": row.course_id,
            "branch_id": row.branch_id,
            "academic_year_id": row.academic_year_id,
            "intake_capacity": row.intake_capacity,
            "reserved_seats": row.reserved_seats,
            "filled_seats": row.filled_seats,
            "available_seats": max(
                0,
                row.intake_capacity - row.reserved_seats - row.filled_seats,
            ),
            "waitlist_count": row.waitlist_count,
            "is_active": row.is_active,
        }
        for row in rows
    ]


@router.delete("/seats/{seat_id}")
def delete_course_seats(
    seat_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return delete_record(
        db,
        EduCourseSeat,
        seat_id,
        tenant_id_of(current_user),
    )


# ============================================================
# EXISTING BATCH MANAGEMENT
# Reuse EduBatch from education.py - no duplicate batch table.
# ============================================================


@router.get("/batches")
def list_course_batches(
    course_id: int = None,
    branch_id: int = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return list_records(
        db,
        EduBatch,
        tenant_id_of(current_user),
        course_id=course_id,
        branch_id=branch_id,
    )
