
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError

from app.db.database import get_db
from app.core.deps import get_current_user

from app.models.user import User
from app.models.college import College, CollegeUser, Campus
from app.models.student import StudentProfile
from app.models.student_management import StudentApplication
from app.models.college_application import CollegeApplication
from app.models.college_admission import CollegeAdmission
from app.models.college_course import CollegeProgram
from app.models.college_academic import CollegeAcademicSession
from app.models.college_student import (
    CollegeStudent,
    CollegeStudentActivity,
)
from app.models.college_application_document import (
    CollegeApplicationDocument,
)
from app.models.student_mgmt_ext import SmFeePayment

from app.schemas.college_student import (
    CollegeStudentCreate,
    CollegeStudentUpdate,
    CollegeStudentAcademicUpdate,
    CollegeStudentStatusUpdate,
    CollegeStudentOut,
    CollegeStudentActivityOut,
)


router = APIRouter(
    prefix="/college",
    tags=["College Student Management"],
)


# ============================================================
# COMMON HELPERS
# ============================================================

def get_college_or_404(db, college_id, user):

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


def get_student_or_404(db, student_id, user):

    query = db.query(CollegeStudent).filter(
        CollegeStudent.id == student_id
    )

    if user.role != "super_admin":
        if not user.tenant_id:
            raise HTTPException(403, "Tenant not found")

        query = query.filter(
            CollegeStudent.tenant_id == user.tenant_id
        )

    student = query.first()

    if not student:
        raise HTTPException(404, "College student not found")

    get_college_or_404(
        db,
        student.college_id,
        user,
    )

    return student


def add_student_activity(
    db,
    student,
    action,
    user_id,
    old_value=None,
    new_value=None,
    remarks=None,
):
    db.add(
        CollegeStudentActivity(
            tenant_id=student.tenant_id,
            college_student_id=student.id,
            action=action,
            old_value=str(old_value) if old_value is not None else None,
            new_value=str(new_value) if new_value is not None else None,
            remarks=remarks,
            performed_by=user_id,
        )
    )


def validate_program(db, student, program_id):

    if program_id is None:
        return

    program = db.query(CollegeProgram).filter(
        CollegeProgram.id == program_id,
        CollegeProgram.tenant_id == student.tenant_id,
        CollegeProgram.college_id == student.college_id,
        CollegeProgram.is_active.is_(True),
    ).first()

    if not program:
        raise HTTPException(404, "Active college program not found")


def validate_session(db, student, session_id):

    if session_id is None:
        return

    session = db.query(CollegeAcademicSession).filter(
        CollegeAcademicSession.id == session_id,
        CollegeAcademicSession.tenant_id == student.tenant_id,
        CollegeAcademicSession.college_id == student.college_id,
    ).first()

    if not session:
        raise HTTPException(404, "Academic session not found")


def validate_campus(db, student, campus_id):

    if campus_id is None:
        return

    campus = db.query(Campus).filter(
        Campus.id == campus_id,
        Campus.tenant_id == student.tenant_id,
        Campus.college_id == student.college_id,
        Campus.is_active.is_(True),
    ).first()

    if not campus:
        raise HTTPException(404, "Active campus not found")


# ============================================================
# 1. STUDENT LIST
# GET /college/students
# ============================================================

@router.get(
    "/students",
    response_model=list[CollegeStudentOut],
)
def get_students(
    college_id: int | None = Query(default=None, gt=0),
    campus_id: int | None = Query(default=None, gt=0),
    program_id: int | None = Query(default=None, gt=0),
    academic_session_id: int | None = Query(default=None, gt=0),
    student_status: str | None = Query(default=None),
    search: str | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):

    query = db.query(CollegeStudent)

    if current_user.role != "super_admin":
        if not current_user.tenant_id:
            raise HTTPException(403, "Tenant not found")

        query = query.filter(
            CollegeStudent.tenant_id == current_user.tenant_id
        )

    if college_id is not None:
        get_college_or_404(db, college_id, current_user)

        query = query.filter(
            CollegeStudent.college_id == college_id
        )

    elif current_user.role not in ("super_admin", "admin"):
        assigned_ids = db.query(
            CollegeUser.college_id
        ).filter(
            CollegeUser.user_id == current_user.id,
            CollegeUser.tenant_id == current_user.tenant_id,
        )

        query = query.filter(
            CollegeStudent.college_id.in_(assigned_ids)
        )

    if campus_id is not None:
        query = query.filter(
            CollegeStudent.campus_id == campus_id
        )

    if program_id is not None:
        query = query.filter(
            CollegeStudent.program_id == program_id
        )

    if academic_session_id is not None:
        query = query.filter(
            CollegeStudent.academic_session_id == academic_session_id
        )

    if student_status:
        query = query.filter(
            CollegeStudent.student_status == student_status
        )

    if search:
        value = f"%{search.strip()}%"

        query = query.join(
            StudentProfile,
            StudentProfile.id == CollegeStudent.student_profile_id,
        ).join(
            User,
            User.id == StudentProfile.user_id,
        ).filter(
            or_(
                CollegeStudent.enrollment_number.ilike(value),
                CollegeStudent.roll_number.ilike(value),
                User.full_name.ilike(value),
                User.email.ilike(value),
                User.phone.ilike(value),
                StudentProfile.student_number.ilike(value),
            )
        )

    return query.order_by(
        CollegeStudent.id.desc()
    ).offset(skip).limit(limit).all()


# ============================================================
# 2. STUDENT STATISTICS
# GET /college/students/stats
# ============================================================

@router.get("/students/stats")
def get_student_stats(
    college_id: int | None = Query(default=None, gt=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):

    query = db.query(CollegeStudent)

    if current_user.role != "super_admin":
        if not current_user.tenant_id:
            raise HTTPException(403, "Tenant not found")

        query = query.filter(
            CollegeStudent.tenant_id == current_user.tenant_id
        )

    if college_id is not None:
        get_college_or_404(db, college_id, current_user)

        query = query.filter(
            CollegeStudent.college_id == college_id
        )

    elif current_user.role not in ("super_admin", "admin"):
        assigned_ids = db.query(
            CollegeUser.college_id
        ).filter(
            CollegeUser.user_id == current_user.id,
            CollegeUser.tenant_id == current_user.tenant_id,
        )

        query = query.filter(
            CollegeStudent.college_id.in_(assigned_ids)
        )

    return {
        "total_students": query.count(),
        "active": query.filter(
            CollegeStudent.student_status == "active"
        ).count(),
        "inactive": query.filter(
            CollegeStudent.student_status == "inactive"
        ).count(),
        "graduated": query.filter(
            CollegeStudent.student_status == "graduated"
        ).count(),
        "alumni": query.filter(
            CollegeStudent.student_status == "alumni"
        ).count(),
        "transferred": query.filter(
            CollegeStudent.student_status == "transferred"
        ).count(),
        "dropped": query.filter(
            CollegeStudent.student_status == "dropped"
        ).count(),
    }


# ============================================================
# 3. CREATE STUDENT FROM CONFIRMED ADMISSION
# POST /college/students
# ============================================================

@router.post(
    "/students",
    response_model=CollegeStudentOut,
)
def create_student(
    payload: CollegeStudentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):

    admission_query = db.query(CollegeAdmission).filter(
        CollegeAdmission.id == payload.admission_id
    )

    if current_user.role != "super_admin":
        if not current_user.tenant_id:
            raise HTTPException(403, "Tenant not found")

        admission_query = admission_query.filter(
            CollegeAdmission.tenant_id == current_user.tenant_id
        )

    admission = admission_query.first()

    if not admission:
        raise HTTPException(404, "Admission not found")

    get_college_or_404(
        db,
        admission.college_id,
        current_user,
    )

    if admission.admission_status != "confirmed":
        raise HTTPException(
            400,
            "Only confirmed admissions can be converted into students",
        )

    existing = db.query(CollegeStudent).filter(
        CollegeStudent.tenant_id == admission.tenant_id,
        CollegeStudent.admission_id == admission.id,
    ).first()

    if existing:
        raise HTTPException(
            409,
            "Student record already exists for this admission",
        )

    college_application = db.query(CollegeApplication).filter(
        CollegeApplication.id == admission.college_application_id,
        CollegeApplication.tenant_id == admission.tenant_id,
        CollegeApplication.college_id == admission.college_id,
    ).first()

    if not college_application:
        raise HTTPException(404, "College application not found")

    application = db.query(StudentApplication).filter(
        StudentApplication.id == college_application.application_id,
        StudentApplication.tenant_id == admission.tenant_id,
    ).first()

    if not application:
        raise HTTPException(404, "Student application not found")

    profile = db.query(StudentProfile).filter(
        StudentProfile.id == application.student_profile_id,
        StudentProfile.tenant_id == admission.tenant_id,
    ).first()

    if not profile:
        raise HTTPException(404, "Student profile not found")

    student = CollegeStudent(
        tenant_id=admission.tenant_id,
        college_id=admission.college_id,
        campus_id=college_application.campus_id,
        college_application_id=college_application.id,
        admission_id=admission.id,
        student_profile_id=profile.id,
        program_id=college_application.program_id,
        academic_session_id=college_application.academic_session_id,
        enrollment_number=f"STU-{admission.tenant_id}-{datetime.now(timezone.utc).year}-{admission.id:06d}",
        roll_number=payload.roll_number,
        batch_name=payload.batch_name,
        section=payload.section,
        student_status="active",
        internal_notes=payload.internal_notes,
        created_by=current_user.id,
    )

    try:
        db.add(student)
        db.flush()

        add_student_activity(
            db,
            student,
            "student_created",
            current_user.id,
            new_value=student.enrollment_number,
            remarks="Student created from confirmed admission",
        )

        db.commit()
        db.refresh(student)

        return student

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409,
            "Student record already exists or enrollment number is duplicated",
        )

    except Exception:
        db.rollback()
        raise


# ============================================================
# 4. STUDENT DETAIL
# GET /college/students/{student_id}
# ============================================================

@router.get("/students/{student_id}")
def get_student_detail(
    student_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):

    student = get_student_or_404(
        db,
        student_id,
        current_user,
    )

    profile = db.query(StudentProfile).filter(
        StudentProfile.id == student.student_profile_id,
        StudentProfile.tenant_id == student.tenant_id,
    ).first()

    if not profile:
        raise HTTPException(404, "Student profile not found")

    user = db.query(User).filter(
        User.id == profile.user_id
    ).first()

    if not user:
        raise HTTPException(404, "Student user not found")

    application = db.query(StudentApplication).filter(
        StudentApplication.id == (
            db.query(CollegeApplication.application_id)
            .filter(CollegeApplication.id == student.college_application_id)
            .scalar_subquery()
        ),
        StudentApplication.tenant_id == student.tenant_id,
    ).first()

    documents = db.query(
        CollegeApplicationDocument
    ).filter(
        CollegeApplicationDocument.tenant_id == student.tenant_id,
        CollegeApplicationDocument.college_application_id
        == student.college_application_id,
    ).all()

    payments = db.query(SmFeePayment).filter(
        SmFeePayment.tenant_id == student.tenant_id,
        SmFeePayment.student_profile_id == student.student_profile_id,
    ).order_by(
        SmFeePayment.id.desc()
    ).all()

    return {
        "student": {
            "id": student.id,
            "enrollment_number": student.enrollment_number,
            "roll_number": student.roll_number,
            "batch_name": student.batch_name,
            "section": student.section,
            "student_status": student.student_status,
            "portal_access_enabled": student.portal_access_enabled,
            "college_id": student.college_id,
            "campus_id": student.campus_id,
            "program_id": student.program_id,
            "academic_session_id": student.academic_session_id,
        },
        "profile": {
            "student_profile_id": profile.id,
            "student_number": profile.student_number,
            "name": user.full_name,
            "email": user.email,
            "phone": user.phone,
            "date_of_birth": profile.date_of_birth,
            "gender": profile.gender,
            "nationality": profile.nationality,
            "address": profile.address,
            "city": profile.city,
            "state": profile.state,
            "country": profile.country,
            "postal_code": profile.postal_code,
            "guardian_name": profile.guardian_name,
            "guardian_relationship": profile.guardian_relationship,
            "guardian_phone": profile.guardian_phone,
            "guardian_email": profile.guardian_email,
            "emergency_contact_name": profile.emergency_contact_name,
            "emergency_contact_phone": profile.emergency_contact_phone,
        },
        "academics": {
            "last_qualification": profile.last_qualification,
            "previous_institution": profile.previous_institution,
            "passing_year": profile.passing_year,
            "percentage": profile.percentage,
            "interested_course": profile.interested_course,
            "academic_info": profile.academic_info or {},
        },
        "application": {
            "id": application.id if application else None,
            "application_number": application.application_number if application else None,
            "status": application.status if application else None,
        },
        "documents": [
            {
                "id": d.id,
                "document_type": d.document_type,
                "document_name": d.document_name,
                "document_url": d.document_url,
                "status": d.status,
                "remarks": d.remarks,
            }
            for d in documents
        ],
        "payments": [
            {
                "id": p.id,
                "receipt_number": p.receipt_number,
                "amount": float(p.amount),
                "mode": p.mode,
                "reference": p.reference,
                "paid_on": p.paid_on,
                "note": p.note,
            }
            for p in payments
        ],
        "internal_notes": student.internal_notes,
    }


# ============================================================
# 5. UPDATE STUDENT PROFILE / BASIC DETAILS
# PATCH /college/students/{student_id}
# ============================================================

@router.patch(
    "/students/{student_id}",
    response_model=CollegeStudentOut,
)
def update_student(
    student_id: int,
    payload: CollegeStudentUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):

    student = get_student_or_404(
        db,
        student_id,
        current_user,
    )

    update_data = payload.model_dump(exclude_unset=True)

    for field, value in update_data.items():
        old_value = getattr(student, field)

        if old_value != value:
            setattr(student, field, value)

            add_student_activity(
                db,
                student,
                f"{field}_updated",
                current_user.id,
                old_value=old_value,
                new_value=value,
            )

    student.updated_by = current_user.id

    db.commit()
    db.refresh(student)

    return student


# ============================================================
# 6. UPDATE ACADEMIC DETAILS
# PATCH /college/students/{student_id}/academics
# ============================================================

@router.patch(
    "/students/{student_id}/academics",
    response_model=CollegeStudentOut,
)
def update_student_academics(
    student_id: int,
    payload: CollegeStudentAcademicUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):

    student = get_student_or_404(
        db,
        student_id,
        current_user,
    )

    data = payload.model_dump(exclude_unset=True)

    if "program_id" in data:
        validate_program(db, student, data["program_id"])

    if "academic_session_id" in data:
        validate_session(db, student, data["academic_session_id"])

    if "campus_id" in data:
        validate_campus(db, student, data["campus_id"])

    for field, value in data.items():
        old_value = getattr(student, field)

        if old_value != value:
            setattr(student, field, value)

            add_student_activity(
                db,
                student,
                f"academic_{field}_updated",
                current_user.id,
                old_value=old_value,
                new_value=value,
            )

    student.updated_by = current_user.id

    db.commit()
    db.refresh(student)

    return student


# ============================================================
# 7. UPDATE STUDENT STATUS
# PATCH /college/students/{student_id}/status
# ============================================================

@router.patch(
    "/students/{student_id}/status",
    response_model=CollegeStudentOut,
)
def update_student_status(
    student_id: int,
    payload: CollegeStudentStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):

    student = get_student_or_404(
        db,
        student_id,
        current_user,
    )

    old_status = student.student_status
    new_status = payload.student_status

    if old_status == new_status:
        return student

    student.student_status = new_status
    student.status_updated_by = current_user.id
    student.updated_by = current_user.id

    add_student_activity(
        db,
        student,
        "student_status_changed",
        current_user.id,
        old_value=old_status,
        new_value=new_status,
        remarks=payload.remarks,
    )

    db.commit()
    db.refresh(student)

    return student


# ============================================================
# 8. STUDENT ACTIVITY HISTORY
# GET /college/students/{student_id}/history
# ============================================================

@router.get(
    "/students/{student_id}/history",
    response_model=list[CollegeStudentActivityOut],
)
def get_student_history(
    student_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):

    student = get_student_or_404(
        db,
        student_id,
        current_user,
    )

    return db.query(CollegeStudentActivity).filter(
        CollegeStudentActivity.tenant_id == student.tenant_id,
        CollegeStudentActivity.college_student_id == student.id,
    ).order_by(
        CollegeStudentActivity.id.desc()
    ).all()
