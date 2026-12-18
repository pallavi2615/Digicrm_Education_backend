from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.db.database import get_db
from app.core.deps import get_current_user
from app.core.security import hash_password
from app.models.user import User
from app.models.college import College, CollegeUser
from app.models.student import StudentProfile
from app.models.student_management import StudentCounsellingSession, StudentApplication
from app.models.student_mgmt_ext import SmApplicationDocument
from app.schemas.counselling import (
    CollegeCounsellorCreate,
    CounsellorOut,
    CounsellorMeetingCreate,
    CounsellingMeetingOut,
    CounsellingMeetingUpdate,
    CounsellingDocumentOut,
)

router = APIRouter(prefix="/counselling", tags=["Counselling Management"])

SUPER_ADMIN = "super_admin"
ADMIN = "admin"
COLLEGE_PORTAL = "college_portal"
COUNSELLOR_ROLE = "counsellor"
AGENT_ROLES = {"agent", "agency", "sub_agent"}


def _college_access(db: Session, college_id: int, user: User) -> College:
    q = db.query(College).filter(College.id == college_id)
    if user.role != SUPER_ADMIN:
        if not user.tenant_id:
            raise HTTPException(403, "Tenant not found for current user")
        q = q.filter(College.tenant_id == user.tenant_id)
    college = q.first()
    if not college:
        raise HTTPException(404, "College not found")

    if user.role == COLLEGE_PORTAL or user.role not in {SUPER_ADMIN, ADMIN, COLLEGE_PORTAL}:
        assigned = db.query(CollegeUser.id).filter(
            CollegeUser.college_id == college.id,
            CollegeUser.user_id == user.id,
            CollegeUser.tenant_id == college.tenant_id,
        ).first()
        if not assigned:
            raise HTTPException(403, "You are not assigned to this college")
    return college


def _agent_college_access(db: Session, college_id: int, user: User) -> College:
    if user.role not in AGENT_ROLES | {SUPER_ADMIN, ADMIN}:
        raise HTTPException(403, "Only agent portal users can access this college")
    q = db.query(College).filter(College.id == college_id)
    if user.role != SUPER_ADMIN:
        if not user.tenant_id:
            raise HTTPException(403, "Tenant not found for current user")
        q = q.filter(College.tenant_id == user.tenant_id)
    college = q.first()
    if not college:
        raise HTTPException(404, "College not found")
    return college


def _counsellor_out(user: User, college: College):
    return CounsellorOut(
        user_id=user.id,
        full_name=user.full_name,
        email=user.email,
        phone=user.phone,
        college_id=college.id,
        college_name=college.institution_name,
        status=user.status,
    )


def _get_student(db: Session, tenant_id: int, student_profile_id: int):
    student = db.query(StudentProfile).filter(
        StudentProfile.id == student_profile_id,
        StudentProfile.tenant_id == tenant_id,
    ).first()
    if not student:
        raise HTTPException(404, "Student not found in this college tenant")
    student_user = db.query(User).filter(User.id == student.user_id).first()
    if not student_user:
        raise HTTPException(404, "Student user account not found")
    return student, student_user


def _get_assigned_counsellor(db: Session, college: College, counsellor_user_id: int):
    return (
        db.query(User)
        .join(CollegeUser, CollegeUser.user_id == User.id)
        .filter(
            User.id == counsellor_user_id,
            User.tenant_id == college.tenant_id,
            User.role == COUNSELLOR_ROLE,
            User.status == "active",
            CollegeUser.college_id == college.id,
            CollegeUser.tenant_id == college.tenant_id,
        )
        .first()
    )


@router.post(
    "/colleges/{college_id}/counsellors",
    status_code=status.HTTP_201_CREATED,
)
def create_college_counsellor(
    college_id: int,
    payload: CollegeCounsellorCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create a dedicated counsellor login and assign it to this college."""
    if current_user.role not in {SUPER_ADMIN, ADMIN, COLLEGE_PORTAL}:
        raise HTTPException(403, "Only college portal/admin can create counsellors")

    college = _college_access(db, college_id, current_user)
    email = str(payload.email).strip().lower()

    if db.query(User.id).filter(func.lower(User.email) == email).first():
        raise HTTPException(409, "Email already registered")

    counsellor = User(
        full_name=payload.full_name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        role=COUNSELLOR_ROLE,
        status="active",
        tenant_id=college.tenant_id,
        phone=payload.phone,
        designation="Counsellor",
        department="Counselling",
        invited_by=current_user.id,
        email_verified=False,
        must_change_password=False,
        is_onboarded=False,
    )
    try:
        db.add(counsellor)
        db.flush()
        db.add(CollegeUser(
            tenant_id=college.tenant_id,
            college_id=college.id,
            user_id=counsellor.id,
            assigned_by=current_user.id,
        ))
        db.commit()
        db.refresh(counsellor)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Counsellor could not be created; email may already exist")

    return {
        "message": "Counsellor account created and assigned successfully",
        "user_id": counsellor.id,
        "counsellor": _counsellor_out(counsellor, college),
    }


@router.get("/colleges/{college_id}/counsellors", response_model=list[CounsellorOut])
def list_college_counsellors(
    college_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    college = _college_access(db, college_id, current_user)
    rows = (
        db.query(User)
        .join(CollegeUser, CollegeUser.user_id == User.id)
        .filter(
            CollegeUser.college_id == college.id,
            CollegeUser.tenant_id == college.tenant_id,
            User.tenant_id == college.tenant_id,
            User.role == COUNSELLOR_ROLE,
        )
        .order_by(User.full_name.asc())
        .all()
    )
    return [_counsellor_out(row, college) for row in rows]


@router.get("/agent/colleges/{college_id}/counsellors", response_model=list[CounsellorOut])
def agent_get_college_counsellors(
    college_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    college = _agent_college_access(db, college_id, current_user)
    rows = (
        db.query(User)
        .join(CollegeUser, CollegeUser.user_id == User.id)
        .filter(
            CollegeUser.college_id == college.id,
            CollegeUser.tenant_id == college.tenant_id,
            User.tenant_id == college.tenant_id,
            User.role == COUNSELLOR_ROLE,
            User.status == "active",
        )
        .order_by(User.full_name.asc())
        .all()
    )
    return [_counsellor_out(row, college) for row in rows]


@router.post("/agent/meetings", response_model=CounsellingMeetingOut, status_code=201)
def schedule_counselling_meeting(
    payload: CounsellorMeetingCreate,
    college_id: int = Query(..., gt=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.role not in AGENT_ROLES | {SUPER_ADMIN, ADMIN}:
        raise HTTPException(403, "Only agent portal users can schedule counselling meetings")
    college = _agent_college_access(db, college_id, current_user)
    student, student_user = _get_student(db, college.tenant_id, payload.student_profile_id)
    counsellor = _get_assigned_counsellor(db, college, payload.counsellor_user_id)
    if not counsellor:
        raise HTTPException(404, "Selected counsellor is not active for this college")

    scheduled_at = payload.scheduled_at
    now = datetime.now(scheduled_at.tzinfo) if scheduled_at.tzinfo else datetime.utcnow()
    if scheduled_at <= now:
        raise HTTPException(422, "scheduled_at must be in the future")

    session = StudentCounsellingSession(
        tenant_id=college.tenant_id,
        student_profile_id=student.id,
        student_name=student_user.full_name,
        phone=student_user.phone or "",
        course=student.interested_course,
        # Existing table stores counsellor as text, so persist a stable unique email marker.
        counsellor=counsellor.email,
        scheduled_at=scheduled_at,
        mode=payload.mode,
        status="scheduled",
        notes=payload.notes,
        created_by=current_user.id,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return CounsellingMeetingOut(
        id=session.id,
        student_profile_id=session.student_profile_id,
        student_name=session.student_name,
        phone=session.phone,
        course=session.course,
        counsellor=counsellor.full_name,
        counsellor_user_id=counsellor.id,
        scheduled_at=session.scheduled_at,
        mode=session.mode,
        status=session.status,
        outcome=session.outcome,
        notes=session.notes,
        created_by=session.created_by,
    )


@router.get("/counsellor/meetings", response_model=list[CounsellingMeetingOut])
def counsellor_my_meetings(
    status_filter: Optional[str] = Query(None, alias="status"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.role != COUNSELLOR_ROLE:
        raise HTTPException(403, "Counsellor account required")
    q = db.query(StudentCounsellingSession).filter(
        StudentCounsellingSession.tenant_id == current_user.tenant_id,
        StudentCounsellingSession.counsellor == current_user.email,
    )
    if status_filter:
        q = q.filter(StudentCounsellingSession.status == status_filter)
    sessions = q.order_by(StudentCounsellingSession.scheduled_at.asc()).all()
    results = []
    for session in sessions:
        results.append(CounsellingMeetingOut(
            id=session.id,
            student_profile_id=session.student_profile_id,
            student_name=session.student_name,
            phone=session.phone,
            course=session.course,
            counsellor=current_user.full_name,
            counsellor_user_id=current_user.id,
            scheduled_at=session.scheduled_at,
            mode=session.mode,
            status=session.status,
            outcome=session.outcome,
            notes=session.notes,
            created_by=session.created_by,
        ))
    return results


@router.patch("/meetings/{meeting_id}", response_model=CounsellingMeetingOut)
def update_counselling_meeting(
    meeting_id: int,
    payload: CounsellingMeetingUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    meeting = db.query(StudentCounsellingSession).filter(
        StudentCounsellingSession.id == meeting_id,
        StudentCounsellingSession.tenant_id == current_user.tenant_id,
    ).first()
    if not meeting:
        raise HTTPException(404, "Counselling meeting not found")

    is_counsellor = (
        current_user.role == COUNSELLOR_ROLE
        and meeting.counsellor == current_user.email
    )
    is_creator = meeting.created_by == current_user.id
    if not (is_counsellor or is_creator or current_user.role in {SUPER_ADMIN, ADMIN}):
        raise HTTPException(403, "You cannot update this counselling meeting")

    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(meeting, key, value)
    db.commit()
    db.refresh(meeting)

    counsellor_name = current_user.full_name if is_counsellor else meeting.counsellor
    return CounsellingMeetingOut(
        id=meeting.id,
        student_profile_id=meeting.student_profile_id,
        student_name=meeting.student_name,
        phone=meeting.phone,
        course=meeting.course,
        counsellor=counsellor_name,
        counsellor_user_id=current_user.id if is_counsellor else None,
        scheduled_at=meeting.scheduled_at,
        mode=meeting.mode,
        status=meeting.status,
        outcome=meeting.outcome,
        notes=meeting.notes,
        created_by=meeting.created_by,
    )


@router.get("/students/{student_profile_id}/documents", response_model=list[CounsellingDocumentOut])
def get_student_documents_for_counselling(
    student_profile_id: int,
    college_id: int = Query(..., gt=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return uploaded/verified/rejected application documents for a student."""
    if current_user.role in AGENT_ROLES | {SUPER_ADMIN, ADMIN}:
        college = _agent_college_access(db, college_id, current_user)
    elif current_user.role in {COLLEGE_PORTAL, COUNSELLOR_ROLE}:
        college = _college_access(db, college_id, current_user)
        if current_user.role == COUNSELLOR_ROLE:
            assigned_counsellor = _get_assigned_counsellor(db, college, current_user.id)
            if not assigned_counsellor:
                raise HTTPException(403, "Counsellor is not assigned to this college")
    else:
        raise HTTPException(403, "Not allowed to view counselling documents")

    _get_student(db, college.tenant_id, student_profile_id)
    applications = db.query(StudentApplication).filter(
        StudentApplication.tenant_id == college.tenant_id,
        StudentApplication.student_profile_id == student_profile_id,
    ).all()
    app_ids = [app.id for app in applications]
    if not app_ids:
        return []
    docs = db.query(SmApplicationDocument).filter(
        SmApplicationDocument.tenant_id == college.tenant_id,
        SmApplicationDocument.application_id.in_(app_ids),
    ).order_by(SmApplicationDocument.id.desc()).all()

    return [
        CounsellingDocumentOut(
            id=doc.id,
            application_id=doc.application_id,
            document_type=doc.document_type,
            file_name=doc.file_name,
            file_url=doc.file_url,
            status=doc.status,
            rejection_reason=doc.rejection_reason,
            uploaded_at=doc.uploaded_at,
            verified_at=doc.verified_at,
        )
        for doc in docs
    ]
