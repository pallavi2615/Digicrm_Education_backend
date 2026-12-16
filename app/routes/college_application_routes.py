
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from sqlalchemy.inspection import inspect

from app.db.database import get_db
from app.core.deps import get_current_user

from app.models.user import User
from app.models.student import StudentProfile
from app.models.college import College, CollegeUser, Campus
from app.models.college_course import CollegeProgram
from app.models.college_academic import CollegeAcademicSession
from app.models.student_management import StudentApplication

from app.models.college_application import (
    CollegeApplication,
    CollegeApplicationActivity,
)

from app.schemas.college_application import (
    CollegeApplicationCreate,
    CollegeApplicationAssign,
    CollegeApplicationReview,
    CollegeApplicationPriorityUpdate,
    CollegeApplicationOut,
    CollegeApplicationActivityOut,
)


router = APIRouter(
    prefix="/college",
    tags=["College Application Management"],
)


# ============================================================
# COMMON HELPERS
# ============================================================

def get_college_or_404(
    db: Session,
    college_id: int,
    user: User,
):
    if user.role == "super_admin":
        college = db.query(College).filter(
            College.id == college_id
        ).first()
    else:
        if not user.tenant_id:
            raise HTTPException(403, "Tenant not found")

        college = db.query(College).filter(
            College.id == college_id,
            College.tenant_id == user.tenant_id,
        ).first()

    if not college:
        raise HTTPException(404, "College not found")

    if user.role in ("super_admin", "admin"):
        return college

    assignment = db.query(CollegeUser).filter(
        CollegeUser.college_id == college.id,
        CollegeUser.tenant_id == college.tenant_id,
        CollegeUser.user_id == user.id,
    ).first()

    if not assignment:
        raise HTTPException(404, "College not found")

    return college


def get_application_or_404(
    db: Session,
    college_application_id: int,
    user: User,
):
    query = db.query(CollegeApplication).filter(
        CollegeApplication.id == college_application_id
    )

    if user.role != "super_admin":
        if not user.tenant_id:
            raise HTTPException(403, "Tenant not found")

        query = query.filter(
            CollegeApplication.tenant_id == user.tenant_id
        )

    record = query.first()

    if not record:
        raise HTTPException(404, "College application not found")

    get_college_or_404(db, record.college_id, user)

    return record


def add_activity(
    db: Session,
    record: CollegeApplication,
    action: str,
    user_id: int,
    old_status=None,
    new_status=None,
    remarks=None,
):
    activity = CollegeApplicationActivity(
        tenant_id=record.tenant_id,
        college_application_id=record.id,
        action=action,
        old_status=old_status,
        new_status=new_status,
        remarks=remarks,
        performed_by=user_id,
    )
    db.add(activity)


def get_model_label(obj, candidates, fallback):
    """
    Read a display label without assuming every model
    uses the same column name.
    """
    for field in candidates:
        value = getattr(obj, field, None)

        if value is not None and str(value).strip():
            return str(value)

    return f"{fallback} #{obj.id}"


# ============================================================
# VALIDATE APPLICATION AND RELATED DROPDOWN IDS
# ============================================================

def validate_application_scope(
    db: Session,
    college: College,
    payload: CollegeApplicationCreate,
):
    application = db.query(StudentApplication).filter(
        StudentApplication.id == payload.application_id,
        StudentApplication.tenant_id == college.tenant_id,
    ).first()

    if not application:
        raise HTTPException(
            404,
            "Student application not found in this tenant",
        )

    if payload.program_id:
        program = db.query(CollegeProgram).filter(
            CollegeProgram.id == payload.program_id,
            CollegeProgram.college_id == college.id,
            CollegeProgram.tenant_id == college.tenant_id,
        ).first()

        if not program:
            raise HTTPException(404, "College program not found")

        if not program.is_active or not program.application_visible:
            raise HTTPException(
                400,
                "This program is not accepting applications",
            )

    if payload.campus_id:
        campus = db.query(Campus).filter(
            Campus.id == payload.campus_id,
            Campus.college_id == college.id,
            Campus.tenant_id == college.tenant_id,
            Campus.is_active.is_(True),
        ).first()

        if not campus:
            raise HTTPException(404, "Active campus not found")

    if payload.academic_session_id:
        academic_session = db.query(CollegeAcademicSession).filter(
            CollegeAcademicSession.id == payload.academic_session_id,
            CollegeAcademicSession.college_id == college.id,
            CollegeAcademicSession.tenant_id == college.tenant_id,
        ).first()

        if not academic_session:
            raise HTTPException(404, "Academic session not found")

    return application


# ============================================================
# FORM DROPDOWN 1: COLLEGES
# GET /college/dropdowns/colleges
# ============================================================

@router.get("/dropdowns/colleges")
def college_dropdown(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(College).filter(
        College.is_active.is_(True)
    )

    if current_user.role != "super_admin":
        if not current_user.tenant_id:
            raise HTTPException(403, "Tenant not found")

        query = query.filter(
            College.tenant_id == current_user.tenant_id
        )

    if current_user.role not in ("super_admin", "admin"):
        assigned_ids = db.query(
            CollegeUser.college_id
        ).filter(
            CollegeUser.user_id == current_user.id,
            CollegeUser.tenant_id == current_user.tenant_id,
        )

        query = query.filter(College.id.in_(assigned_ids))

    rows = query.order_by(
        College.institution_name.asc()
    ).all()

    return [
        {
            "id": row.id,
            "label": row.institution_name,
            "institution_name": row.institution_name,
        }
        for row in rows
    ]


# ============================================================
# FORM DROPDOWN 2: PROGRAMS
# GET /college/dropdowns/programs?college_id=1
# ============================================================

@router.get("/dropdowns/programs")
def program_dropdown(
    college_id: int = Query(gt=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    college = get_college_or_404(
        db, college_id, current_user
    )

    rows = db.query(CollegeProgram).filter(
        CollegeProgram.tenant_id == college.tenant_id,
        CollegeProgram.college_id == college.id,
        CollegeProgram.is_active.is_(True),
        CollegeProgram.application_visible.is_(True),
    ).order_by(
        CollegeProgram.id.desc()
    ).all()

    return [
        {
            "id": row.id,
            "label": get_model_label(
                row,
                ["program_name", "name", "title", "course_name"],
                "Program",
            ),
            "college_id": row.college_id,
        }
        for row in rows
    ]


# ============================================================
# FORM DROPDOWN 3: CAMPUSES
# GET /college/dropdowns/campuses?college_id=1
# ============================================================

@router.get("/dropdowns/campuses")
def campus_dropdown(
    college_id: int = Query(gt=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    college = get_college_or_404(
        db, college_id, current_user
    )

    rows = db.query(Campus).filter(
        Campus.tenant_id == college.tenant_id,
        Campus.college_id == college.id,
        Campus.is_active.is_(True),
    ).order_by(
        Campus.id.desc()
    ).all()

    return [
        {
            "id": row.id,
            "label": get_model_label(
                row,
                ["campus_name", "name", "campus_title", "title"],
                "Campus",
            ),
            "college_id": row.college_id,
        }
        for row in rows
    ]


# ============================================================
# FORM DROPDOWN 4: ACADEMIC SESSIONS
# GET /college/dropdowns/academic-sessions?college_id=1
# ============================================================

@router.get("/dropdowns/academic-sessions")
def academic_session_dropdown(
    college_id: int = Query(gt=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    college = get_college_or_404(
        db, college_id, current_user
    )

    rows = db.query(CollegeAcademicSession).filter(
        CollegeAcademicSession.tenant_id == college.tenant_id,
        CollegeAcademicSession.college_id == college.id,
    ).order_by(
        CollegeAcademicSession.id.desc()
    ).all()

    return [
        {
            "id": row.id,
            "label": get_model_label(
                row,
                [
                    "session_name",
                    "academic_year",
                    "session",
                    "name",
                    "title",
                    "year",
                ],
                "Academic Session",
            ),
            "college_id": row.college_id,
        }
        for row in rows
    ]


# ============================================================
# FORM DROPDOWN 5: STUDENT APPLICATIONS
# GET /college/dropdowns/student-applications?college_id=1
# ============================================================

@router.get("/dropdowns/student-applications")
def student_application_dropdown(
    college_id: int = Query(gt=0),
    search: str = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    college = get_college_or_404(
        db, college_id, current_user
    )

    existing_application_ids = db.query(
        CollegeApplication.application_id
    ).filter(
        CollegeApplication.tenant_id == college.tenant_id,
        CollegeApplication.college_id == college.id,
    )

    query = (
        db.query(
            StudentApplication,
            StudentProfile,
            User,
        )
        .join(
            StudentProfile,
            StudentProfile.id == StudentApplication.student_profile_id,
        )
        .join(
            User,
            User.id == StudentProfile.user_id,
        )
        .filter(
            StudentApplication.tenant_id == college.tenant_id,
            StudentProfile.tenant_id == college.tenant_id,
            User.tenant_id == college.tenant_id,
            ~StudentApplication.id.in_(existing_application_ids),
        )
    )

    if search:
        search_value = f"%{search.strip()}%"

        query = query.filter(
            StudentApplication.application_number.ilike(search_value)
            |
            User.full_name.ilike(search_value)
            |
            StudentApplication.course.ilike(search_value)
            |
            StudentApplication.branch.ilike(search_value)
        )

    rows = query.order_by(
        StudentApplication.created_at.desc()
    ).offset(skip).limit(limit).all()

    return [
        {
            "id": application.id,
            "application_id": application.id,
            "application_number": application.application_number,
            "student_profile_id": profile.id,
            "student_number": profile.student_number,
            "student_name": student.full_name,
            "course": application.course,
            "branch": application.branch,
            "status": application.status,
            "label": (
                f"{application.application_number} - "
                f"{student.full_name}"
            ),
        }
        for application, profile, student in rows
    ]


# ============================================================
# CREATE / ADD APPLICATION TO COLLEGE REVIEW QUEUE
# POST /college/applications
# ============================================================

@router.post(
    "/applications",
    response_model=CollegeApplicationOut,
    status_code=201,
)
def create_college_application(
    payload: CollegeApplicationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    college = get_college_or_404(
        db,
        payload.college_id,
        current_user,
    )

    if not college.is_active:
        raise HTTPException(400, "College is inactive")

    application = validate_application_scope(
        db,
        college,
        payload,
    )

    existing = db.query(CollegeApplication).filter(
        CollegeApplication.tenant_id == college.tenant_id,
        CollegeApplication.college_id == college.id,
        CollegeApplication.application_id == application.id,
    ).first()

    if existing:
        raise HTTPException(
            409,
            "This application is already added to this college",
        )

    record = CollegeApplication(
        tenant_id=college.tenant_id,
        college_id=college.id,
        application_id=application.id,
        program_id=payload.program_id,
        campus_id=payload.campus_id,
        academic_session_id=payload.academic_session_id,
        source=payload.source,
        priority=payload.priority,
        review_status="submitted",
        created_by=current_user.id,
        updated_by=current_user.id,
    )

    db.add(record)

    try:
        db.flush()

        add_activity(
            db,
            record,
            action="application_received",
            user_id=current_user.id,
            new_status="submitted",
            remarks="Application added to college review queue",
        )

        db.commit()
        db.refresh(record)

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409,
            "Application already exists for this college",
        )

    return record


# ============================================================
# UPDATE COLLEGE APPLICATION
# PUT /college/applications/{college_application_id}
# ============================================================

@router.put(
    "/applications/{college_application_id}",
    response_model=CollegeApplicationOut,
)
def update_college_application(
    college_application_id: int,
    payload: CollegeApplicationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    record = get_application_or_404(
        db,
        college_application_id,
        current_user,
    )

    new_college = get_college_or_404(
        db,
        payload.college_id,
        current_user,
    )

    if not new_college.is_active:
        raise HTTPException(400, "College is inactive")

    # A college application cannot be moved to another tenant.
    if new_college.tenant_id != record.tenant_id:
        raise HTTPException(
            400,
            "College must belong to the same tenant",
        )

    application = validate_application_scope(
        db,
        new_college,
        payload,
    )

    # Duplicate check, excluding the current record.
    duplicate = db.query(CollegeApplication).filter(
        CollegeApplication.tenant_id == new_college.tenant_id,
        CollegeApplication.college_id == new_college.id,
        CollegeApplication.application_id == application.id,
        CollegeApplication.id != record.id,
    ).first()

    if duplicate:
        raise HTTPException(
            409,
            "This student application is already added to this college",
        )

    old_values = {
        "college_id": record.college_id,
        "application_id": record.application_id,
        "program_id": record.program_id,
        "campus_id": record.campus_id,
        "academic_session_id": record.academic_session_id,
    }

    record.college_id = new_college.id
    record.application_id = application.id
    record.program_id = payload.program_id
    record.campus_id = payload.campus_id
    record.academic_session_id = payload.academic_session_id
    record.source = payload.source
    record.priority = payload.priority
    record.updated_by = current_user.id

    add_activity(
        db,
        record,
        action="application_updated",
        user_id=current_user.id,
        remarks=f"Application details updated. Previous values: {old_values}",
    )

    try:
        db.commit()
        db.refresh(record)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409,
            "Application update failed due to duplicate or invalid data",
        )

    return record


# ============================================================
# LIST COLLEGE APPLICATIONS
# GET /college/applications
# ============================================================

@router.get(
    "/applications",
    response_model=list[CollegeApplicationOut],
)
def list_college_applications(
    college_id: int = Query(gt=0),
    review_status: str = Query(default=None),
    program_id: int = Query(default=None, gt=0),
    campus_id: int = Query(default=None, gt=0),
    academic_session_id: int = Query(default=None, gt=0),
    priority: str = Query(default=None),
    assigned_to: int = Query(default=None, gt=0),
    source: str = Query(default=None),
    search: str = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    college = get_college_or_404(
        db,
        college_id,
        current_user,
    )

    query = db.query(CollegeApplication).filter(
        CollegeApplication.tenant_id == college.tenant_id,
        CollegeApplication.college_id == college.id,
    )

    if review_status:
        query = query.filter(
            CollegeApplication.review_status == review_status
        )

    if program_id:
        query = query.filter(
            CollegeApplication.program_id == program_id
        )

    if campus_id:
        query = query.filter(
            CollegeApplication.campus_id == campus_id
        )

    if academic_session_id:
        query = query.filter(
            CollegeApplication.academic_session_id == academic_session_id
        )

    if priority:
        query = query.filter(
            CollegeApplication.priority == priority
        )

    if assigned_to:
        query = query.filter(
            CollegeApplication.assigned_to == assigned_to
        )

    if source:
        query = query.filter(
            CollegeApplication.source == source
        )

    if search:
        search_value = f"%{search.strip()}%"

        query = query.join(
            StudentApplication,
            StudentApplication.id == CollegeApplication.application_id,
        ).filter(
            StudentApplication.application_number.ilike(search_value)
        )

    return (
        query.order_by(CollegeApplication.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


# ============================================================
# GET APPLICATION DETAILS
# GET /college/applications/{college_application_id}
# ============================================================

@router.get(
    "/applications/{college_application_id}",
    response_model=CollegeApplicationOut,
)
def get_college_application(
    college_application_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return get_application_or_404(
        db,
        college_application_id,
        current_user,
    )


# ============================================================
# ASSIGN APPLICATION TO STAFF
# PATCH /college/applications/{id}/assign
# ============================================================

@router.patch(
    "/applications/{college_application_id}/assign",
    response_model=CollegeApplicationOut,
)
def assign_college_application(
    college_application_id: int,
    payload: CollegeApplicationAssign,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    record = get_application_or_404(
        db,
        college_application_id,
        current_user,
    )

    assigned_user = db.query(User).filter(
        User.id == payload.assigned_to,
        User.tenant_id == record.tenant_id,
    ).first()

    if not assigned_user:
        raise HTTPException(
            404,
            "Assigned user not found in this tenant",
        )

    if assigned_user.role not in ("super_admin", "admin"):
        assignment = db.query(CollegeUser).filter(
            CollegeUser.college_id == record.college_id,
            CollegeUser.tenant_id == record.tenant_id,
            CollegeUser.user_id == assigned_user.id,
        ).first()

        if not assignment:
            raise HTTPException(
                400,
                "User is not assigned to this college",
            )

    old_status = record.review_status

    record.assigned_to = assigned_user.id
    record.assigned_by = current_user.id
    record.assigned_at = datetime.now(timezone.utc)
    record.updated_by = current_user.id

    if record.review_status == "submitted":
        record.review_status = "assigned"

    add_activity(
        db,
        record,
        action="application_assigned",
        user_id=current_user.id,
        old_status=old_status,
        new_status=record.review_status,
        remarks=payload.remarks,
    )

    db.commit()
    db.refresh(record)

    return record


# ============================================================
# APPLICATION REVIEW / APPROVAL / REJECTION
# PATCH /college/applications/{id}/review
# ============================================================

@router.patch(
    "/applications/{college_application_id}/review",
    response_model=CollegeApplicationOut,
)
def review_college_application(
    college_application_id: int,
    payload: CollegeApplicationReview,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    record = get_application_or_404(
        db,
        college_application_id,
        current_user,
    )

    if record.review_status in ("approved", "rejected", "withdrawn"):
        raise HTTPException(
            400,
            "This application is already in a final review state",
        )

    if (
        payload.review_status == "rejected"
        and not payload.rejection_reason
    ):
        raise HTTPException(
            422,
            "Rejection reason is required",
        )

    if (
        payload.review_status == "information_requested"
        and not payload.information_requested
    ):
        raise HTTPException(
            422,
            "Information requested details are required",
        )

    old_status = record.review_status

    record.review_status = payload.review_status
    record.remarks = payload.remarks
    record.rejection_reason = (
        payload.rejection_reason
        if payload.review_status == "rejected"
        else None
    )
    record.information_requested = (
        payload.information_requested
        if payload.review_status == "information_requested"
        else None
    )
    record.updated_by = current_user.id

    add_activity(
        db,
        record,
        action="application_reviewed",
        user_id=current_user.id,
        old_status=old_status,
        new_status=payload.review_status,
        remarks=(
            payload.rejection_reason
            if payload.review_status == "rejected"
            else payload.information_requested
            if payload.review_status == "information_requested"
            else payload.remarks
        ),
    )

    db.commit()
    db.refresh(record)

    return record


# ============================================================
# UPDATE APPLICATION PRIORITY
# PATCH /college/applications/{id}/priority
# ============================================================

@router.patch(
    "/applications/{college_application_id}/priority",
    response_model=CollegeApplicationOut,
)
def update_application_priority(
    college_application_id: int,
    payload: CollegeApplicationPriorityUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    record = get_application_or_404(
        db,
        college_application_id,
        current_user,
    )

    record.priority = payload.priority
    record.updated_by = current_user.id

    add_activity(
        db,
        record,
        action="priority_updated",
        user_id=current_user.id,
        remarks=f"Priority changed to {payload.priority}",
    )

    db.commit()
    db.refresh(record)

    return record


# ============================================================
# APPLICATION ACTIVITY TIMELINE
# GET /college/applications/{id}/activities
# ============================================================

@router.get(
    "/applications/{college_application_id}/activities",
    response_model=list[CollegeApplicationActivityOut],
)
def get_application_activities(
    college_application_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    record = get_application_or_404(
        db,
        college_application_id,
        current_user,
    )

    return (
        db.query(CollegeApplicationActivity)
        .filter(
            CollegeApplicationActivity.tenant_id == record.tenant_id,
            CollegeApplicationActivity.college_application_id == record.id,
        )
        .order_by(CollegeApplicationActivity.created_at.desc())
        .all()
    )
