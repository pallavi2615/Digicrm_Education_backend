"""Student Management API  ->  /api/v1/student   (replaces the old student_management_routes.py)

ADD STUDENT / ALL STUDENTS
  GET   /overview                         stage-wise counts for the dashboard cards
  GET   /students                         list (stage, search, counsellor, branch, course)
  POST  /students                         add student (personal, address, guardian, academic, course, fee)
  GET   /students/{id}                    full profile (+ counselling, applications, enrollment, fees, history)
  PATCH /students/{id}                    edit student
  PUT   /students/{id}/academics          qualifications + entrance exams
  POST  /students/{id}/drop               drop student (reason required)
COUNSELLING
  GET/POST /counselling, GET /counselling/stats, GET /counselling/student/{id},
  GET/PATCH/DELETE /counselling/{id}      sessions: schedule -> complete / no_show / cancel / reschedule
  GET/PUT /students/{id}/counselling-needs   course, budget, city, hostel, loan, career goals
  GET /followups, POST /students/{id}/followups, PATCH /followups/{id}
APPLICATIONS
  GET/POST /applications, GET/PATCH /applications/{id}, PATCH /applications/{id}/status
  POST/GET /applications/{id}/documents, PATCH /documents/{id}/verify, DELETE /documents/{id}
ENROLLED
  POST /applications/{id}/enroll          accepted application -> enrolled student
  GET  /enrolled, GET /enrolled/stats, PATCH /students/{id}/enrollment
  GET/POST /students/{id}/payments        fee installments + receipt
  POST /students/{id}/fee-reminder
Stage flow: lead -> counselling -> applied -> enrolled  (dropped from any stage)
"""
import re
import secrets
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.core.security import hash_password
from app.core.permissions import (
    STUDENT_CREATE_PERMS, STUDENT_READ_PERMS, STUDENT_UPDATE_PERMS, require_any_permission,
)
from app.models.user import User
from app.models.student import StudentProfile
from app.models.student_management import (
    StudentManagementDetail, StudentApplication, StudentCounsellingSession, StudentFeeReminder,
)
from app.models.student_mgmt_ext import (
    SmCounsellingNeed, SmFollowup, SmApplicationDocument, SmEnrollment, SmFeePayment, SmStageHistory,
)
from app.schemas.student_management_document import DocumentUpload, VerifyIn

router = APIRouter(prefix="/student", tags=["Student Management"])

require_read = require_any_permission(*STUDENT_READ_PERMS, allow_admin_roles=True)
require_create = require_any_permission(*STUDENT_CREATE_PERMS, allow_admin_roles=True)
require_update = require_any_permission(*STUDENT_UPDATE_PERMS, allow_admin_roles=True)
require_delete = require_any_permission("students.delete", "student_forms.manage", allow_admin_roles=True)

STAGES = ("lead", "counselling", "applied", "enrolled", "dropped")
STAGE_RANK = {"lead": 0, "counselling": 1, "applied": 2, "enrolled": 3}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^\+?[0-9][0-9\s\-]{5,18}$")
DEFAULT_DOCS = ["Passport Photo", "ID Proof (Aadhaar)", "10th Marksheet", "12th Marksheet"]

AppStatus = Literal["submitted", "docs_pending", "under_review", "offer_sent", "accepted", "rejected"]
APP_FLOW = {
    "submitted": {"docs_pending", "under_review", "rejected"},
    "docs_pending": {"submitted", "under_review", "rejected"},
    "under_review": {"docs_pending", "offer_sent", "rejected"},
    "offer_sent": {"under_review", "accepted", "rejected"},
    "accepted": set(),                 # next step is POST /applications/{id}/enroll
    "rejected": {"submitted"},         # reopen
}
SessionMode = Literal["In person", "Phone", "Video"]
SessionStatus = Literal["scheduled", "completed", "no_show", "cancelled"]


# ───────────────────────── helpers ─────────────────────────

def get_tenant_id(user) -> int:
    t = getattr(user, "tenant_id", None)
    if t is None:
        raise HTTPException(status_code=400, detail="User is not associated with a tenant")
    return t


def _iso(v):
    return v.isoformat() if v else None


def _f(v):
    return float(v) if v is not None else None


def get_student_or_404(db, tenant_id, student_id) -> StudentProfile:
    s = db.query(StudentProfile).filter(
        StudentProfile.id == student_id, StudentProfile.tenant_id == tenant_id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Student not found")
    return s


def get_or_create_detail(db, tenant_id, profile) -> StudentManagementDetail:
    d = db.query(StudentManagementDetail).filter(
        StudentManagementDetail.student_profile_id == profile.id,
        StudentManagementDetail.tenant_id == tenant_id).first()
    if not d:
        d = StudentManagementDetail(tenant_id=tenant_id, student_profile_id=profile.id,
                                    course=profile.interested_course, stage="lead", fee_total=0, fee_paid=0)
        db.add(d)
        db.flush()
    return d


def set_stage(db, tenant_id, profile, new, user_id, remarks=None, forward_only=True):
    """Change stage + write history. forward_only: auto-moves never go backwards / out of dropped."""
    d = get_or_create_detail(db, tenant_id, profile)
    old = d.stage or "lead"
    if new == old:
        return d
    if forward_only and (old == "dropped" or new == "dropped" or STAGE_RANK[new] < STAGE_RANK.get(old, 0)):
        return d
    d.stage = new
    db.add(SmStageHistory(tenant_id=tenant_id, student_profile_id=profile.id, old_stage=old,
                          new_stage=new, changed_by=user_id, remarks=remarks))
    return d


def student_response(profile, user, detail=None, enrollment=None) -> dict:
    return {
        "id": profile.id,
        "student_number": profile.student_number,
        "name": user.full_name,
        "phone": user.phone or "",
        "email": user.email,
        "city": profile.city or "",
        "course": ((detail.course if detail else None) or profile.interested_course or ""),
        "batch": detail.batch if detail else None,
        "branch": (detail.branch if detail else None) or "",
        "counsellor": (detail.counsellor if detail else None) or "",
        "source": (detail.source if detail else None) or "",
        "stage": (detail.stage if detail else None) or "lead",
        "fee_total": (detail.fee_total if detail else None) or 0,
        "fee_paid": (detail.fee_paid if detail else None) or 0,
        "attendance": detail.attendance if detail else None,
        "guardian_name": profile.guardian_name or "",
        "guardian_phone": profile.guardian_phone or "",
        "last_score": detail.last_score if detail else None,
        "created_at": _iso(profile.created_at),
        "notes": (detail.notes if detail else None) or "",
        "enrollment_number": enrollment.enrollment_number if enrollment else None,
    }


def profile_full(p: StudentProfile) -> dict:
    return {
        "date_of_birth": _iso(p.date_of_birth), "gender": p.gender, "nationality": p.nationality,
        "address": p.address, "city": p.city, "state": p.state, "country": p.country,
        "postal_code": p.postal_code,
        "guardian_name": p.guardian_name, "guardian_relationship": p.guardian_relationship,
        "guardian_phone": p.guardian_phone, "guardian_email": p.guardian_email,
        "emergency_contact_name": p.emergency_contact_name, "emergency_contact_phone": p.emergency_contact_phone,
        "last_qualification": p.last_qualification, "previous_institution": p.previous_institution,
        "passing_year": p.passing_year, "percentage": p.percentage, "interested_course": p.interested_course,
        "academic_info": p.academic_info or {}, "student_status": p.student_status,
    }


def _check_phone(phone: str):
    if not PHONE_RE.match(phone):
        raise HTTPException(status_code=422, detail="Phone number is not valid")


def _check_profile_values(dob, passing_year, percentage):
    if dob and dob >= date.today():
        raise HTTPException(status_code=422, detail="Date of birth must be in the past")
    if passing_year is not None and not (1980 <= passing_year <= date.today().year + 1):
        raise HTTPException(status_code=422, detail="Passing year is not valid")
    if percentage not in (None, ""):
        try:
            pv = float(str(percentage).replace("%", ""))
        except ValueError:
            raise HTTPException(status_code=422, detail="Percentage must be a number")
        if not 0 <= pv <= 100:
            raise HTTPException(status_code=422, detail="Percentage must be between 0 and 100")


# ═════════════════════════ ADD STUDENT / ALL STUDENTS ═════════════════════════

class StudentCreateSchema(BaseModel):
    # basic (required)
    name: str = Field(min_length=1, max_length=255)
    phone: str = Field(min_length=5, max_length=30)
    email: str = Field(min_length=5, max_length=255)
    # personal
    date_of_birth: Optional[date] = None
    gender: Optional[Literal["male", "female", "other"]] = None
    nationality: Optional[str] = Field(default=None, max_length=100)
    # address
    address: Optional[str] = Field(default=None, max_length=500)
    city: Optional[str] = Field(default=None, max_length=100)
    state: Optional[str] = Field(default=None, max_length=100)
    country: Optional[str] = Field(default=None, max_length=100)
    postal_code: Optional[str] = Field(default=None, max_length=20)
    # guardian / emergency
    guardian_name: Optional[str] = Field(default=None, max_length=200)
    guardian_relationship: Optional[str] = Field(default=None, max_length=100)
    guardian_phone: Optional[str] = Field(default=None, max_length=30)
    guardian_email: Optional[str] = Field(default=None, max_length=255)
    emergency_contact_name: Optional[str] = Field(default=None, max_length=200)
    emergency_contact_phone: Optional[str] = Field(default=None, max_length=30)
    # academic
    last_qualification: Optional[str] = Field(default=None, max_length=200)
    previous_institution: Optional[str] = Field(default=None, max_length=255)
    passing_year: Optional[int] = None
    percentage: Optional[str] = Field(default=None, max_length=20)
    # course & management
    course: Optional[str] = None
    branch: Optional[str] = None
    counsellor: Optional[str] = None
    source: Optional[str] = None            # website / walk-in / referral / social / call
    fee_total: float = Field(default=0, ge=0)
    fee_paid: float = Field(default=0, ge=0)
    notes: Optional[str] = None


class StudentUpdateSchema(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    phone: Optional[str] = Field(default=None, min_length=5, max_length=30)
    email: Optional[str] = Field(default=None, min_length=5, max_length=255)
    date_of_birth: Optional[date] = None
    gender: Optional[Literal["male", "female", "other"]] = None
    nationality: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    country: Optional[str] = None
    postal_code: Optional[str] = None
    guardian_name: Optional[str] = None
    guardian_relationship: Optional[str] = None
    guardian_phone: Optional[str] = None
    guardian_email: Optional[str] = None
    emergency_contact_name: Optional[str] = None
    emergency_contact_phone: Optional[str] = None
    last_qualification: Optional[str] = None
    previous_institution: Optional[str] = None
    passing_year: Optional[int] = None
    percentage: Optional[str] = None
    course: Optional[str] = None
    branch: Optional[str] = None
    counsellor: Optional[str] = None
    source: Optional[str] = None
    fee_total: Optional[float] = Field(default=None, ge=0)
    notes: Optional[str] = None


class QualificationIn(BaseModel):
    qualification: str = Field(min_length=1, max_length=100)     # 10th / 12th / Graduation
    board_university: Optional[str] = None
    institution: Optional[str] = None
    year: Optional[int] = None
    percentage: Optional[float] = Field(default=None, ge=0, le=100)
    stream: Optional[str] = None


class EntranceExamIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    year: Optional[int] = None
    roll_number: Optional[str] = None
    score: Optional[float] = None
    rank: Optional[int] = Field(default=None, ge=1)


class AcademicsIn(BaseModel):
    qualifications: List[QualificationIn] = []
    entrance_exams: List[EntranceExamIn] = []


class DropIn(BaseModel):
    reason: str = Field(min_length=3)


PROFILE_FIELDS = ("date_of_birth", "gender", "nationality", "address", "city", "state", "country", "postal_code",
                  "guardian_name", "guardian_relationship", "guardian_phone", "guardian_email",
                  "emergency_contact_name", "emergency_contact_phone", "last_qualification",
                  "previous_institution", "passing_year", "percentage")


def _next_receipt(db, tenant_id):
    return f"RCP-{tenant_id}-{uuid.uuid4().hex[:8].upper()}"


@router.get("/overview")
def overview(db: Session = Depends(get_db), current_user: User = Depends(require_read)):
    t = get_tenant_id(current_user)
    D = StudentManagementDetail
    total = db.query(func.count(StudentProfile.id)).filter(StudentProfile.tenant_id == t).scalar() or 0
    by_stage = dict(db.query(D.stage, func.count(D.id)).filter(D.tenant_id == t).group_by(D.stage).all())
    no_row = total - sum(by_stage.values())          # students without a management row count as leads
    by_stage["lead"] = by_stage.get("lead", 0) + max(no_row, 0)
    apps = dict(db.query(StudentApplication.status, func.count(StudentApplication.id))
                .filter(StudentApplication.tenant_id == t).group_by(StudentApplication.status).all())
    fee = db.query(func.coalesce(func.sum(D.fee_total), 0), func.coalesce(func.sum(D.fee_paid), 0)).filter(
        D.tenant_id == t, D.stage == "enrolled").first()
    followups_due = db.query(func.count(SmFollowup.id)).filter(
        SmFollowup.tenant_id == t, SmFollowup.status == "pending",
        SmFollowup.due_at <= datetime.now(timezone.utc)).scalar() or 0
    return {"total_students": total, "by_stage": {s: by_stage.get(s, 0) for s in STAGES},
            "applications_by_status": apps,
            "enrolled_fees": {"total": float(fee[0]), "collected": float(fee[1]), "pending": float(fee[0] - fee[1])},
            "followups_due": followups_due}


@router.get("/students")
def list_students(
    stage: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None, description="name / phone / email / student number"),
    counsellor: Optional[str] = None, branch: Optional[str] = None, course: Optional[str] = None,
    limit: int = Query(default=1000, ge=1, le=5000), offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db), current_user: User = Depends(require_read),
):
    t = get_tenant_id(current_user)
    if stage and stage not in STAGES:
        raise HTTPException(status_code=400, detail="Invalid student stage")
    D = StudentManagementDetail
    q = (db.query(StudentProfile, User, D, SmEnrollment)
         .join(User, User.id == StudentProfile.user_id)
         .outerjoin(D, D.student_profile_id == StudentProfile.id)
         .outerjoin(SmEnrollment, SmEnrollment.student_profile_id == StudentProfile.id)
         .filter(StudentProfile.tenant_id == t))
    if stage:
        q = q.filter(or_(D.stage == "lead", D.student_profile_id.is_(None))) if stage == "lead" else q.filter(D.stage == stage)
    if counsellor:
        q = q.filter(func.lower(D.counsellor) == counsellor.strip().lower())
    if branch:
        q = q.filter(func.lower(D.branch) == branch.strip().lower())
    if course:
        q = q.filter(func.lower(D.course) == course.strip().lower())
    if search and search.strip():
        s = f"%{search.strip().lower()}%"
        q = q.filter(or_(func.lower(User.full_name).like(s), func.lower(User.email).like(s),
                         User.phone.like(f"%{search.strip()}%"), func.lower(StudentProfile.student_number).like(s)))
    total = q.count()
    rows = q.order_by(StudentProfile.id.desc()).offset(offset).limit(limit).all()
    return {"students": [student_response(p, u, d, e) for p, u, d, e in rows], "total": total}


@router.post("/students")
def create_student(payload: StudentCreateSchema, db: Session = Depends(get_db),
                   current_user: User = Depends(require_create)):
    t = get_tenant_id(current_user)
    name, phone, email = payload.name.strip(), payload.phone.strip(), payload.email.strip().lower()
    if not name:
        raise HTTPException(status_code=422, detail="Name cannot be empty")
    if not EMAIL_RE.match(email):
        raise HTTPException(status_code=422, detail="Email must be a valid email address")
    _check_phone(phone)
    for ph in (payload.guardian_phone, payload.emergency_contact_phone):
        if ph:
            _check_phone(ph.strip())
    _check_profile_values(payload.date_of_birth, payload.passing_year, payload.percentage)
    if payload.fee_paid > payload.fee_total:
        raise HTTPException(status_code=400, detail="Fee paid cannot be greater than total fee")
    if db.query(User).filter(func.lower(User.email) == email).first():
        raise HTTPException(status_code=409, detail="Email already exists")
    if db.query(User).filter(User.phone == phone, User.tenant_id == t, User.role == "student").first():
        raise HTTPException(status_code=409, detail="Phone already registered for this tenant")

    temp_password = secrets.token_urlsafe(12)
    try:
        user = User(full_name=name, email=email, phone=phone, password_hash=hash_password(temp_password),
                    role="student", status="active", tenant_id=t, is_onboarded=False,
                    email_verified=False, must_change_password=True)
        db.add(user)
        db.flush()
        profile = StudentProfile(
            tenant_id=t, user_id=user.id, student_number=f"STU-{t}-{uuid.uuid4().hex[:10].upper()}",
            interested_course=payload.course, academic_info={},
            **{k: getattr(payload, k) for k in PROFILE_FIELDS})
        db.add(profile)
        db.flush()
        detail = StudentManagementDetail(
            tenant_id=t, student_profile_id=profile.id, course=payload.course, branch=payload.branch,
            counsellor=payload.counsellor, source=payload.source, stage="lead",
            fee_total=payload.fee_total, fee_paid=payload.fee_paid, notes=payload.notes)
        db.add(detail)
        db.add(SmStageHistory(tenant_id=t, student_profile_id=profile.id, old_stage=None, new_stage="lead",
                              changed_by=current_user.id, remarks="Student added"))
        if payload.fee_paid > 0:   # opening payment so the fee ledger always adds up
            db.add(SmFeePayment(tenant_id=t, student_profile_id=profile.id, receipt_number=_next_receipt(db, t),
                                amount=payload.fee_paid, mode="cash", note="Paid at registration",
                                received_by=current_user.id))
        db.flush()
        data = student_response(profile, user, detail)
        db.commit()
        return {"message": "Student created successfully", "student": data,
                "temporary_password": temp_password, "must_change_password": True}
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Student could not be created because duplicate or conflicting data already exists")
    except Exception:
        db.rollback()
        raise


@router.get("/students/{student_id}")
def get_student(student_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_read)):
    t = get_tenant_id(current_user)
    p = get_student_or_404(db, t, student_id)
    u = db.query(User).filter(User.id == p.user_id).first()
    d = get_or_create_detail(db, t, p)
    enr = db.query(SmEnrollment).filter(SmEnrollment.student_profile_id == p.id, SmEnrollment.tenant_id == t).first()
    need = db.query(SmCounsellingNeed).filter(SmCounsellingNeed.student_profile_id == p.id).first()
    sessions = db.query(StudentCounsellingSession).filter(
        StudentCounsellingSession.tenant_id == t, StudentCounsellingSession.student_profile_id == p.id
    ).order_by(StudentCounsellingSession.scheduled_at.desc()).all()
    apps = db.query(StudentApplication).filter(
        StudentApplication.tenant_id == t, StudentApplication.student_profile_id == p.id
    ).order_by(StudentApplication.id.desc()).all()
    fups = db.query(SmFollowup).filter(SmFollowup.tenant_id == t, SmFollowup.student_profile_id == p.id,
                                       SmFollowup.status == "pending").order_by(SmFollowup.due_at).all()
    hist = db.query(SmStageHistory).filter(SmStageHistory.tenant_id == t, SmStageHistory.student_profile_id == p.id
                                           ).order_by(SmStageHistory.id.desc()).all()
    out = {
        **student_response(p, u, d, enr), **profile_full(p),
        "counselling_needs": need_out(need) if need else None,
        "counselling_sessions": [serialize_session(s) for s in sessions],
        "pending_followups": [ser_followup(f) for f in fups],
        "applications": [ser_app(a) for a in apps],
        "enrollment": ser_enrollment(enr) if enr else None,
        "fee": fee_summary(d),
        "stage_history": [{"old_stage": h.old_stage, "new_stage": h.new_stage, "remarks": h.remarks,
                           "created_at": _iso(h.created_at)} for h in hist],
    }
    db.commit()
    return out


@router.patch("/students/{student_id}")
def update_student(student_id: int, payload: StudentUpdateSchema, db: Session = Depends(get_db),
                   current_user: User = Depends(require_update)):
    t = get_tenant_id(current_user)
    p = get_student_or_404(db, t, student_id)
    u = db.query(User).filter(User.id == p.user_id).first()
    d = get_or_create_detail(db, t, p)
    ch = payload.model_dump(exclude_unset=True)

    if "email" in ch:
        email = (ch["email"] or "").strip().lower()
        if not EMAIL_RE.match(email):
            raise HTTPException(status_code=422, detail="Email must be a valid email address")
        if db.query(User.id).filter(func.lower(User.email) == email, User.id != u.id).first():
            raise HTTPException(status_code=409, detail="Email already exists")
        ch["email"] = email
    if "phone" in ch:
        ch["phone"] = (ch["phone"] or "").strip()
        _check_phone(ch["phone"])
        if db.query(User.id).filter(User.phone == ch["phone"], User.tenant_id == t, User.role == "student",
                                    User.id != u.id).first():
            raise HTTPException(status_code=409, detail="Phone already registered for this tenant")
    _check_profile_values(ch.get("date_of_birth"), ch.get("passing_year"), ch.get("percentage"))
    if "fee_total" in ch:
        if ch["fee_total"] is None:
            del ch["fee_total"]
        elif ch["fee_total"] < (d.fee_paid or 0):
            raise HTTPException(status_code=400, detail="Total fee cannot be less than the amount already paid")

    try:
        for k in ("name", "phone", "email"):
            if k in ch and ch[k]:
                setattr(u, "full_name" if k == "name" else k, ch[k].strip() if k == "name" else ch[k])
        for k in PROFILE_FIELDS:
            if k in ch:
                setattr(p, k, ch[k])
        if "course" in ch:
            p.interested_course = ch["course"]
            d.course = ch["course"]
        for k in ("branch", "counsellor", "source", "notes", "fee_total"):
            if k in ch:
                setattr(d, k, ch[k])
        db.flush()
        out = student_response(p, u, d)
        db.commit()
        return {"message": "Student updated successfully", "student": out}
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Duplicate or conflicting data")
    except Exception:
        db.rollback()
        raise


@router.put("/students/{student_id}/academics")
def set_academics(student_id: int, payload: AcademicsIn, db: Session = Depends(get_db),
                  current_user: User = Depends(require_update)):
    t = get_tenant_id(current_user)
    p = get_student_or_404(db, t, student_id)
    for q in payload.qualifications:
        _check_profile_values(None, q.year, None)
    info = dict(p.academic_info or {})
    info["qualifications"] = [q.model_dump() for q in payload.qualifications]
    info["entrance_exams"] = [e.model_dump() for e in payload.entrance_exams]
    p.academic_info = info                      # new dict -> change is detected
    db.commit()
    return {"message": "Academic details saved", "academic_info": info}


@router.post("/students/{student_id}/drop")
def drop_student(student_id: int, payload: DropIn, db: Session = Depends(get_db),
                 current_user: User = Depends(require_update)):
    t = get_tenant_id(current_user)
    p = get_student_or_404(db, t, student_id)
    d = get_or_create_detail(db, t, p)
    if d.stage == "dropped":
        raise HTTPException(status_code=409, detail="Student is already dropped")
    try:
        set_stage(db, t, p, "dropped", current_user.id, payload.reason.strip(), forward_only=False)
        enr = db.query(SmEnrollment).filter(SmEnrollment.student_profile_id == p.id, SmEnrollment.tenant_id == t).first()
        if enr:
            enr.status, enr.drop_reason = "dropped", payload.reason.strip()
        for f in db.query(SmFollowup).filter(SmFollowup.tenant_id == t, SmFollowup.student_profile_id == p.id,
                                             SmFollowup.status == "pending").all():
            f.status = "cancelled"
        db.commit()
        return {"message": "Student dropped", "id": p.id, "stage": "dropped"}
    except Exception:
        db.rollback()
        raise


# ═════════════════════════ COUNSELLING ═════════════════════════

class CounsellingCreateSchema(BaseModel):
    student_name: str = Field(min_length=1, max_length=255)
    phone: str = Field(min_length=5, max_length=30)
    student_profile_id: Optional[int] = None
    course: Optional[str] = None
    counsellor: Optional[str] = None
    scheduled_at: datetime
    mode: SessionMode = "In person"
    notes: Optional[str] = None


class CounsellingUpdateSchema(BaseModel):
    status: Optional[SessionStatus] = None
    outcome: Optional[str] = None
    notes: Optional[str] = None
    scheduled_at: Optional[datetime] = None
    mode: Optional[SessionMode] = None
    course: Optional[str] = None
    counsellor: Optional[str] = None
    followup_at: Optional[datetime] = None       # when completing: schedule the next follow-up


class NeedsIn(BaseModel):
    preferred_courses: List[str] = []
    min_budget: Optional[float] = Field(default=None, ge=0)
    max_budget: Optional[float] = Field(default=None, ge=0)
    budget_type: Optional[Literal["annual", "total"]] = None
    preferred_city: Optional[str] = None
    preferred_state: Optional[str] = None
    study_mode: Optional[Literal["regular", "distance", "online"]] = None
    hostel_required: bool = False
    loan_required: bool = False
    career_goals: Optional[str] = None
    additional_requirements: Optional[str] = None


class FollowupIn(BaseModel):
    due_at: datetime
    followup_type: Literal["call", "whatsapp", "email", "meeting"] = "call"
    notes: Optional[str] = None


class FollowupUpdate(BaseModel):
    status: Optional[Literal["pending", "done", "cancelled"]] = None
    due_at: Optional[datetime] = None
    notes: Optional[str] = None
    result: Optional[str] = None


def serialize_session(r) -> dict:
    return {"id": r.id, "student_id": r.student_profile_id, "student_name": r.student_name, "phone": r.phone,
            "course": r.course or "", "counsellor": r.counsellor or "", "scheduled_at": _iso(r.scheduled_at),
            "mode": r.mode, "status": r.status, "outcome": r.outcome, "notes": r.notes or ""}


def need_out(n: SmCounsellingNeed) -> dict:
    return {"preferred_courses": n.preferred_courses or [], "min_budget": _f(n.min_budget),
            "max_budget": _f(n.max_budget), "budget_type": n.budget_type, "preferred_city": n.preferred_city,
            "preferred_state": n.preferred_state, "study_mode": n.study_mode, "hostel_required": n.hostel_required,
            "loan_required": n.loan_required, "career_goals": n.career_goals,
            "additional_requirements": n.additional_requirements}


def ser_followup(f: SmFollowup) -> dict:
    return {"id": f.id, "student_id": f.student_profile_id, "session_id": f.session_id,
            "followup_type": f.followup_type, "due_at": _iso(f.due_at), "status": f.status,
            "notes": f.notes, "result": f.result, "completed_at": _iso(f.completed_at)}


def _session_or_404(db, t, sid):
    r = db.query(StudentCounsellingSession).filter(
        StudentCounsellingSession.id == sid, StudentCounsellingSession.tenant_id == t).first()
    if not r:
        raise HTTPException(status_code=404, detail="Session not found")
    return r


@router.get("/counselling")
def list_counselling(
    status: Optional[SessionStatus] = None, counsellor: Optional[str] = None, mode: Optional[SessionMode] = None,
    student_id: Optional[int] = None, search: Optional[str] = Query(default=None, description="name or phone"),
    date_from: Optional[datetime] = None, date_to: Optional[datetime] = None,
    limit: int = Query(default=1000, ge=1, le=5000), offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db), current_user: User = Depends(require_read),
):
    t = get_tenant_id(current_user)
    S = StudentCounsellingSession
    q = db.query(S).filter(S.tenant_id == t)
    if status:
        q = q.filter(S.status == status)
    if counsellor:
        q = q.filter(func.lower(S.counsellor) == counsellor.strip().lower())
    if mode:
        q = q.filter(S.mode == mode)
    if student_id:
        q = q.filter(S.student_profile_id == student_id)
    if search and search.strip():
        q = q.filter(or_(func.lower(S.student_name).like(f"%{search.strip().lower()}%"),
                         S.phone.like(f"%{search.strip()}%")))
    if date_from:
        q = q.filter(S.scheduled_at >= date_from)
    if date_to:
        q = q.filter(S.scheduled_at <= date_to)
    total = q.count()
    rows = q.order_by(S.scheduled_at.desc(), S.id.desc()).offset(offset).limit(limit).all()
    return {"sessions": [serialize_session(r) for r in rows], "total": total}


@router.get("/counselling/stats")
def counselling_stats(tz_offset_minutes: int = Query(default=330, ge=-840, le=840),
                      db: Session = Depends(get_db), current_user: User = Depends(require_read)):
    t = get_tenant_id(current_user)
    S = StudentCounsellingSession
    now = datetime.now(timezone.utc)
    local_midnight = (now + timedelta(minutes=tz_offset_minutes)).replace(hour=0, minute=0, second=0, microsecond=0)
    day_start = local_midnight - timedelta(minutes=tz_offset_minutes)
    day_end = day_start + timedelta(days=1)
    base = db.query(S).filter(S.tenant_id == t)
    by = dict(db.query(S.status, func.count(S.id)).filter(S.tenant_id == t).group_by(S.status).all())
    closed = by.get("completed", 0) + by.get("no_show", 0)
    outcomes = (db.query(S.outcome, func.count(S.id))
                .filter(S.tenant_id == t, S.status == "completed", S.outcome.isnot(None)).group_by(S.outcome).all())
    return {
        "today": base.filter(S.scheduled_at >= day_start, S.scheduled_at < day_end).count(),
        "today_pending": base.filter(S.scheduled_at >= day_start, S.scheduled_at < day_end, S.status == "scheduled").count(),
        "upcoming": base.filter(S.status == "scheduled", S.scheduled_at >= day_end).count(),
        "overdue": base.filter(S.status == "scheduled", S.scheduled_at < day_start).count(),
        "scheduled": by.get("scheduled", 0), "completed": by.get("completed", 0),
        "no_show": by.get("no_show", 0), "cancelled": by.get("cancelled", 0), "total": sum(by.values()),
        "no_show_rate": round(by.get("no_show", 0) / closed * 100) if closed else 0,
        "outcomes": [{"outcome": o, "count": c} for o, c in sorted(outcomes, key=lambda x: -x[1])],
    }


@router.get("/counselling/student/{student_id}")
def student_counselling_history(student_id: int, db: Session = Depends(get_db),
                                current_user: User = Depends(require_read)):
    t = get_tenant_id(current_user)
    get_student_or_404(db, t, student_id)
    S = StudentCounsellingSession
    rows = db.query(S).filter(S.tenant_id == t, S.student_profile_id == student_id
                              ).order_by(S.scheduled_at.desc(), S.id.desc()).all()
    return {"student_id": student_id, "sessions": [serialize_session(r) for r in rows], "total": len(rows)}


@router.get("/counselling/{session_id}")
def get_counselling(session_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_read)):
    return serialize_session(_session_or_404(db, get_tenant_id(current_user), session_id))


@router.post("/counselling")
def create_counselling(payload: CounsellingCreateSchema, db: Session = Depends(get_db),
                       current_user: User = Depends(require_create)):
    t = get_tenant_id(current_user)
    name, phone = payload.student_name.strip(), payload.phone.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Student name cannot be empty")
    if payload.student_profile_id:
        student = get_student_or_404(db, t, payload.student_profile_id)
    else:
        student = (db.query(StudentProfile).join(User, User.id == StudentProfile.user_id)
                   .filter(StudentProfile.tenant_id == t, User.phone == phone).first())
    S = StudentCounsellingSession
    if db.query(S.id).filter(S.tenant_id == t, S.phone == phone, S.scheduled_at == payload.scheduled_at,
                             S.status == "scheduled").first():
        raise HTTPException(status_code=409, detail="A session is already scheduled for this student at that time")
    try:
        row = S(tenant_id=t, student_profile_id=student.id if student else None, student_name=name, phone=phone,
                course=payload.course, counsellor=payload.counsellor, scheduled_at=payload.scheduled_at,
                mode=payload.mode, status="scheduled", notes=payload.notes, created_by=current_user.id)
        db.add(row)
        db.flush()
        if student:
            set_stage(db, t, student, "counselling", current_user.id, "Counselling scheduled")
        out = {"message": "Counselling session created successfully", **serialize_session(row)}
        db.commit()
        return out
    except Exception:
        db.rollback()
        raise


@router.patch("/counselling/{session_id}")
def update_counselling(session_id: int, payload: CounsellingUpdateSchema, db: Session = Depends(get_db),
                       current_user: User = Depends(require_update)):
    t = get_tenant_id(current_user)
    row = _session_or_404(db, t, session_id)
    ch = payload.model_dump(exclude_unset=True)
    followup_at = ch.pop("followup_at", None)
    for nn in ("status", "scheduled_at", "mode"):
        if nn in ch and ch[nn] is None:
            del ch[nn]
    new_status = ch.get("status", row.status)
    outcome = ch.get("outcome", row.outcome)
    if isinstance(outcome, str):
        outcome = outcome.strip() or None
        if "outcome" in ch:
            ch["outcome"] = outcome
    if new_status == "completed" and not outcome:
        raise HTTPException(status_code=400, detail="Outcome is required to complete a session")
    if "scheduled_at" in ch and row.status != "scheduled" and new_status != "scheduled":
        raise HTTPException(status_code=400, detail="Only a scheduled session can be rescheduled")
    if "scheduled_at" in ch and new_status in ("completed", "no_show", "cancelled") and row.status == "scheduled":
        raise HTTPException(status_code=400, detail="Cannot reschedule and close a session in one request")
    if followup_at and new_status != "completed":
        raise HTTPException(status_code=400, detail="followup_at can only be set when completing a session")
    try:
        for k, v in ch.items():
            setattr(row, k, v)
        db.flush()
        if new_status == "completed" and row.student_profile_id:
            stu = db.query(StudentProfile).filter(StudentProfile.id == row.student_profile_id,
                                                  StudentProfile.tenant_id == t).first()
            if stu:
                set_stage(db, t, stu, "counselling", current_user.id, "Counselling completed")
                if followup_at:
                    db.add(SmFollowup(tenant_id=t, student_profile_id=stu.id, session_id=row.id,
                                      due_at=followup_at, created_by=current_user.id,
                                      notes=f"After counselling: {outcome}"))
        out = {"message": "Counselling session updated successfully", **serialize_session(row)}
        db.commit()
        return out
    except Exception:
        db.rollback()
        raise


@router.delete("/counselling/{session_id}")
def delete_counselling(session_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_delete)):
    row = _session_or_404(db, get_tenant_id(current_user), session_id)
    db.delete(row)
    db.commit()
    return {"message": "Counselling session deleted successfully", "id": session_id}


@router.get("/students/{student_id}/counselling-needs")
def get_needs(student_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_read)):
    t = get_tenant_id(current_user)
    get_student_or_404(db, t, student_id)
    n = db.query(SmCounsellingNeed).filter(SmCounsellingNeed.student_profile_id == student_id,
                                           SmCounsellingNeed.tenant_id == t).first()
    return need_out(n) if n else None


@router.put("/students/{student_id}/counselling-needs")
def save_needs(student_id: int, payload: NeedsIn, db: Session = Depends(get_db),
               current_user: User = Depends(require_update)):
    t = get_tenant_id(current_user)
    get_student_or_404(db, t, student_id)
    if payload.min_budget is not None and payload.max_budget is not None and payload.min_budget > payload.max_budget:
        raise HTTPException(status_code=422, detail="min_budget cannot be greater than max_budget")
    data = payload.model_dump()
    data["preferred_courses"] = [c.strip() for c in data["preferred_courses"] if c and c.strip()]
    n = db.query(SmCounsellingNeed).filter(SmCounsellingNeed.student_profile_id == student_id,
                                           SmCounsellingNeed.tenant_id == t).first()
    try:
        if n is None:
            n = SmCounsellingNeed(tenant_id=t, student_profile_id=student_id, **data)
            db.add(n)
        else:
            for k, v in data.items():
                setattr(n, k, v)
        db.flush()
        out = need_out(n)
        db.commit()
        return out
    except Exception:
        db.rollback()
        raise


@router.get("/followups")
def list_followups(status: Optional[Literal["pending", "done", "cancelled"]] = "pending",
                   due_before: Optional[datetime] = None, student_id: Optional[int] = None,
                   limit: int = Query(default=200, ge=1, le=1000), db: Session = Depends(get_db),
                   current_user: User = Depends(require_read)):
    t = get_tenant_id(current_user)
    q = (db.query(SmFollowup, User.full_name).join(StudentProfile, StudentProfile.id == SmFollowup.student_profile_id)
         .join(User, User.id == StudentProfile.user_id).filter(SmFollowup.tenant_id == t))
    if status:
        q = q.filter(SmFollowup.status == status)
    if due_before:
        q = q.filter(SmFollowup.due_at <= due_before)
    if student_id:
        q = q.filter(SmFollowup.student_profile_id == student_id)
    rows = q.order_by(SmFollowup.due_at).limit(limit).all()
    return {"followups": [{**ser_followup(f), "student_name": n} for f, n in rows], "total": len(rows)}


@router.post("/students/{student_id}/followups")
def add_followup(student_id: int, payload: FollowupIn, db: Session = Depends(get_db),
                 current_user: User = Depends(require_create)):
    t = get_tenant_id(current_user)
    get_student_or_404(db, t, student_id)
    f = SmFollowup(tenant_id=t, student_profile_id=student_id, created_by=current_user.id, **payload.model_dump())
    db.add(f)
    db.flush()
    out = ser_followup(f)
    db.commit()
    return out


@router.patch("/followups/{followup_id}")
def update_followup(followup_id: int, payload: FollowupUpdate, db: Session = Depends(get_db),
                    current_user: User = Depends(require_update)):
    t = get_tenant_id(current_user)
    f = db.query(SmFollowup).filter(SmFollowup.id == followup_id, SmFollowup.tenant_id == t).first()
    if not f:
        raise HTTPException(status_code=404, detail="Follow-up not found")
    ch = payload.model_dump(exclude_unset=True)
    if ch.get("status") is None:
        ch.pop("status", None)
    if ch.get("due_at") is None:
        ch.pop("due_at", None)
    if f.status != "pending" and ch.get("status") not in (None, f.status):
        raise HTTPException(status_code=400, detail=f"Follow-up is already {f.status}")
    if ch.get("status") == "done" and not (ch.get("result") or f.result):
        raise HTTPException(status_code=400, detail="Result is required to mark a follow-up done")
    for k, v in ch.items():
        setattr(f, k, v)
    if ch.get("status") == "done":
        f.completed_at = datetime.now(timezone.utc)
    db.flush()
    out = ser_followup(f)
    db.commit()
    return out


# ═════════════════════════ APPLICATIONS ═════════════════════════

class ApplicationCreate(BaseModel):
    student_id: int
    course: str = Field(min_length=1, max_length=255)
    branch: Optional[str] = None
    counsellor: Optional[str] = None
    scholarship: Optional[str] = None
    score_pct: Optional[float] = Field(default=None, ge=0, le=100)
    required_documents: Optional[List[str]] = None       # default checklist if omitted


class ApplicationUpdate(BaseModel):
    course: Optional[str] = Field(default=None, min_length=1)
    branch: Optional[str] = None
    counsellor: Optional[str] = None
    scholarship: Optional[str] = None
    score_pct: Optional[float] = Field(default=None, ge=0, le=100)


class ApplicationStatusSchema(BaseModel):
    status: AppStatus
    rejection_reason: Optional[str] = None


def ser_app(a: StudentApplication) -> dict:
    return {"id": a.id, "application_number": a.application_number, "student_id": a.student_profile_id,
            "course": a.course or "", "branch": a.branch or "", "status": a.status,
            "docs_uploaded": a.docs_uploaded, "docs_total": a.docs_total, "score_pct": a.score_pct,
            "scholarship": a.scholarship or "", "counsellor": a.counsellor or "",
            "applied_on": _iso(a.applied_on), "rejection_reason": a.rejection_reason}


def ser_doc(d: SmApplicationDocument) -> dict:
    return {
        "id": d.id,
        "application_id": d.application_id,
        "document_type": d.document_type,
        "file_name": d.file_name,
        "file_url": d.file_url,
        "status": d.status,
        "rejection_reason": d.rejection_reason,
        "remarks": d.rejection_reason,
        "uploaded_by": d.uploaded_by,
        "uploaded_at": _iso(d.uploaded_at),
        "verified_by": d.verified_by,
        "verified_at": _iso(d.verified_at),
    }


def _app_or_404(db, t, app_id) -> StudentApplication:
    a = db.query(StudentApplication).filter(StudentApplication.id == app_id, StudentApplication.tenant_id == t).first()
    if not a:
        raise HTTPException(status_code=404, detail="Application not found")
    return a


def _sync_doc_counts(db, a: StudentApplication):
    D = SmApplicationDocument
    a.docs_total = db.query(func.count(D.id)).filter(D.application_id == a.id).scalar() or 0
    a.docs_uploaded = db.query(func.count(D.id)).filter(
        D.application_id == a.id, D.file_url.isnot(None), D.status.notin_(["REJECTED", "REUPLOAD_REQUIRED"])).scalar() or 0


@router.get("/applications")
def list_applications(
    status: Optional[AppStatus] = None, student_id: Optional[int] = None, search: Optional[str] = None,
    limit: int = Query(default=1000, ge=1, le=5000), offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db), current_user: User = Depends(require_read),
):
    t = get_tenant_id(current_user)
    q = (db.query(StudentApplication, StudentProfile, User)
         .join(StudentProfile, StudentProfile.id == StudentApplication.student_profile_id)
         .join(User, User.id == StudentProfile.user_id).filter(StudentApplication.tenant_id == t))
    if status:
        q = q.filter(StudentApplication.status == status)
    if student_id:
        q = q.filter(StudentApplication.student_profile_id == student_id)
    if search and search.strip():
        s = f"%{search.strip().lower()}%"
        q = q.filter(or_(func.lower(User.full_name).like(s), func.lower(StudentApplication.application_number).like(s)))
    total = q.count()
    rows = q.order_by(StudentApplication.id.desc()).offset(offset).limit(limit).all()
    return {"applications": [{**ser_app(a), "student_name": u.full_name} for a, p, u in rows], "total": total}


@router.post("/applications")
def create_application(payload: ApplicationCreate, db: Session = Depends(get_db),
                       current_user: User = Depends(require_create)):
    t = get_tenant_id(current_user)
    p = get_student_or_404(db, t, payload.student_id)
    d = get_or_create_detail(db, t, p)
    if d.stage == "dropped":
        raise HTTPException(status_code=400, detail="Dropped student cannot apply")
    if d.stage == "enrolled":
        raise HTTPException(status_code=400, detail="Student is already enrolled")
    course = payload.course.strip()
    if db.query(StudentApplication.id).filter(
            StudentApplication.tenant_id == t, StudentApplication.student_profile_id == p.id,
            func.lower(StudentApplication.course) == course.lower(),
            StudentApplication.status != "rejected").first():
        raise HTTPException(status_code=409, detail="An active application already exists for this course")
    docs = [x.strip() for x in (payload.required_documents if payload.required_documents is not None else DEFAULT_DOCS) if x and x.strip()]
    try:
        a = StudentApplication(
            tenant_id=t, student_profile_id=p.id, application_number=f"APP-{t}-{uuid.uuid4().hex[:8].upper()}",
            course=course, branch=payload.branch or d.branch, status="submitted", docs_uploaded=0,
            docs_total=len(docs), score_pct=payload.score_pct, scholarship=payload.scholarship,
            counsellor=payload.counsellor or d.counsellor)
        db.add(a)
        db.flush()
        for dt in dict.fromkeys(docs):
            db.add(SmApplicationDocument(tenant_id=t, application_id=a.id, document_type=dt))
        db.flush()
        _sync_doc_counts(db, a)
        set_stage(db, t, p, "applied", current_user.id, f"Application {a.application_number}")
        out = {"message": "Application created successfully", **ser_app(a)}
        db.commit()
        return out
    except Exception:
        db.rollback()
        raise


@router.get("/applications/{application_id}")
def get_application(application_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_read)):
    t = get_tenant_id(current_user)
    a = _app_or_404(db, t, application_id)
    docs = db.query(SmApplicationDocument).filter(SmApplicationDocument.application_id == a.id
                                                  ).order_by(SmApplicationDocument.id).all()
    enr = db.query(SmEnrollment).filter(SmEnrollment.application_id == a.id).first()
    return {**ser_app(a), "documents": [ser_doc(d) for d in docs],
            "enrollment": ser_enrollment(enr) if enr else None}


@router.patch("/applications/{application_id}")
def update_application(application_id: int, payload: ApplicationUpdate, db: Session = Depends(get_db),
                       current_user: User = Depends(require_update)):
    t = get_tenant_id(current_user)
    a = _app_or_404(db, t, application_id)
    if a.status in ("accepted", "rejected"):
        raise HTTPException(status_code=400, detail=f"Application is already {a.status}")
    ch = payload.model_dump(exclude_unset=True)
    if ch.get("course") is None:
        ch.pop("course", None)
    for k, v in ch.items():
        setattr(a, k, v)
    db.flush()
    out = ser_app(a)
    db.commit()
    return out


@router.patch("/applications/{application_id}/status")
def update_application_status(application_id: int, payload: ApplicationStatusSchema, db: Session = Depends(get_db),
                              current_user: User = Depends(require_update)):
    t = get_tenant_id(current_user)
    a = _app_or_404(db, t, application_id)
    if payload.status == a.status:
        raise HTTPException(status_code=400, detail=f"Application is already {a.status}")
    if payload.status not in APP_FLOW[a.status]:
        raise HTTPException(status_code=400, detail=f"Cannot move from {a.status} to {payload.status}")
    reason = (payload.rejection_reason or "").strip() or None
    if payload.status == "rejected" and not reason:
        raise HTTPException(status_code=400, detail="Rejection reason is required")
    if payload.status == "offer_sent":
        unverified = db.query(func.count(SmApplicationDocument.id)).filter(
            SmApplicationDocument.application_id == a.id, SmApplicationDocument.status != "VERIFIED").scalar() or 0
        if unverified:
            raise HTTPException(status_code=400, detail=f"{unverified} document(s) are not verified yet")
    try:
        a.status = payload.status
        a.rejection_reason = reason if payload.status == "rejected" else None
        db.flush()
        out = {"message": "Application status updated successfully", "id": a.id, "status": a.status,
               "rejection_reason": a.rejection_reason}
        db.commit()
        return out
    except Exception:
        db.rollback()
        raise


@router.get("/applications/{application_id}/documents")
def list_documents(application_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_read)):
    t = get_tenant_id(current_user)
    a = _app_or_404(db, t, application_id)
    docs = db.query(SmApplicationDocument).filter(SmApplicationDocument.application_id == a.id
                                                  ).order_by(SmApplicationDocument.id).all()
    return {"documents": [ser_doc(d) for d in docs], "docs_uploaded": a.docs_uploaded, "docs_total": a.docs_total}


@router.post("/applications/{application_id}/documents")
def upload_document(application_id: int, payload: DocumentUpload, db: Session = Depends(get_db),
                    current_user: User = Depends(require_create)):
    t = get_tenant_id(current_user)
    a = _app_or_404(db, t, application_id)
    if a.status in ("accepted", "rejected"):
        raise HTTPException(status_code=400, detail=f"Application is already {a.status}")
    D = SmApplicationDocument
    dtype = payload.document_type.strip()
    # fill the checklist row of this type (pending or rejected), otherwise add an extra document
    doc = (db.query(D).filter(D.application_id == a.id, func.lower(D.document_type) == dtype.lower(),
                              or_(D.file_url.is_(None), D.status.in_(["REJECTED", "REUPLOAD_REQUIRED"]))).order_by(D.id).first())
    try:
        if doc is None:
            doc = D(tenant_id=t, application_id=a.id, document_type=dtype)
            db.add(doc)
        doc.file_url, doc.file_name = payload.file_url, payload.file_name
        doc.status, doc.rejection_reason = "UPLOADED", None
        doc.uploaded_by, doc.uploaded_at = current_user.id, datetime.now(timezone.utc)
        doc.verified_by = doc.verified_at = None
        db.flush()
        _sync_doc_counts(db, a)
        if a.status == "docs_pending":
            pending = db.query(func.count(D.id)).filter(D.application_id == a.id, D.file_url.is_(None)).scalar() or 0
            if not pending:
                a.status = "under_review"
        out = {**ser_doc(doc), "docs_uploaded": a.docs_uploaded, "docs_total": a.docs_total,
               "application_status": a.status}
        db.commit()
        return out
    except Exception:
        db.rollback()
        raise


@router.patch("/documents/{doc_id}/verify")
def verify_document(doc_id: int, payload: VerifyIn, db: Session = Depends(get_db),
                    current_user: User = Depends(require_update)):
    t = get_tenant_id(current_user)
    d = db.query(SmApplicationDocument).filter(SmApplicationDocument.id == doc_id,
                                               SmApplicationDocument.tenant_id == t).first()
    if not d:
        raise HTTPException(status_code=404, detail="Document not found")
    if not d.file_url:
        raise HTTPException(status_code=400, detail="Document is not uploaded yet")
    reason = (payload.rejection_reason or "").strip() or None
    if payload.status in ("REJECTED", "REUPLOAD_REQUIRED") and not reason:
        raise HTTPException(status_code=400, detail="Remarks are required for rejection or re-upload request")
    try:
        d.status = payload.status
        d.rejection_reason = reason if payload.status in ("REJECTED", "REUPLOAD_REQUIRED") else None
        d.verified_by, d.verified_at = current_user.id, datetime.now(timezone.utc)
        db.flush()
        a = db.query(StudentApplication).filter(StudentApplication.id == d.application_id).first()
        _sync_doc_counts(db, a)
        if payload.status in ("REJECTED", "REUPLOAD_REQUIRED") and a.status in ("under_review", "submitted"):
            a.status = "docs_pending"          # student/agent must re-upload
        out = {**ser_doc(d), "application_status": a.status}
        db.commit()
        return out
    except Exception:
        db.rollback()
        raise


@router.delete("/documents/{doc_id}")
def delete_document(doc_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_delete)):
    t = get_tenant_id(current_user)
    d = db.query(SmApplicationDocument).filter(SmApplicationDocument.id == doc_id,
                                               SmApplicationDocument.tenant_id == t).first()
    if not d:
        raise HTTPException(status_code=404, detail="Document not found")
    a = db.query(StudentApplication).filter(StudentApplication.id == d.application_id).first()
    db.delete(d)
    db.flush()
    _sync_doc_counts(db, a)
    db.commit()
    return {"message": "Document deleted", "id": doc_id}


# ═════════════════════════ ENROLLED ═════════════════════════

class EnrollIn(BaseModel):
    batch: Optional[str] = None
    branch: Optional[str] = None
    joining_date: Optional[date] = None
    fee_total: Optional[float] = Field(default=None, ge=0)   # final fee after scholarship; keeps current if omitted


class EnrollmentUpdate(BaseModel):
    batch: Optional[str] = None
    branch: Optional[str] = None
    joining_date: Optional[date] = None
    status: Optional[Literal["active", "completed"]] = None
    attendance: Optional[float] = Field(default=None, ge=0, le=100)
    last_score: Optional[float] = Field(default=None, ge=0, le=100)


class PaymentIn(BaseModel):
    amount: float = Field(gt=0)
    mode: Literal["cash", "upi", "card", "bank", "cheque"] = "cash"
    reference: Optional[str] = Field(default=None, max_length=100)
    paid_on: Optional[date] = None
    note: Optional[str] = None


def ser_enrollment(e: SmEnrollment) -> dict:
    return {"id": e.id, "enrollment_number": e.enrollment_number, "course": e.course, "branch": e.branch,
            "batch": e.batch, "joining_date": _iso(e.joining_date), "enrolled_on": _iso(e.enrolled_on),
            "status": e.status, "drop_reason": e.drop_reason, "application_id": e.application_id}


def fee_summary(d: StudentManagementDetail) -> dict:
    total, paid = d.fee_total or 0, d.fee_paid or 0
    return {"total": total, "paid": paid, "pending": max(total - paid, 0),
            "status": "cleared" if total > 0 and paid >= total else ("partial" if paid > 0 else "pending")}


@router.post("/applications/{application_id}/enroll")
def enroll_student(application_id: int, payload: EnrollIn, db: Session = Depends(get_db),
                   current_user: User = Depends(require_update)):
    t = get_tenant_id(current_user)
    a = _app_or_404(db, t, application_id)
    if a.status != "accepted":
        raise HTTPException(status_code=400, detail="Only an accepted application can be enrolled")
    p = get_student_or_404(db, t, a.student_profile_id)
    d = get_or_create_detail(db, t, p)
    enr = db.query(SmEnrollment).filter(SmEnrollment.student_profile_id == p.id, SmEnrollment.tenant_id == t).first()
    if enr and enr.status != "dropped":
        raise HTTPException(status_code=409, detail="Student is already enrolled")
    fee_total = payload.fee_total if payload.fee_total is not None else (d.fee_total or 0)
    if fee_total < (d.fee_paid or 0):
        raise HTTPException(status_code=400, detail="Total fee cannot be less than the amount already paid")
    try:
        d.course, d.branch = a.course, payload.branch or a.branch or d.branch
        d.batch = payload.batch or d.batch
        d.fee_total = fee_total
        if enr is None:
            enr = SmEnrollment(tenant_id=t, student_profile_id=p.id,
                               enrollment_number=f"TMP-{uuid.uuid4().hex[:12]}")
            db.add(enr)
            db.flush()
            enr.enrollment_number = f"ENR-{datetime.now(timezone.utc).year}-{enr.id:05d}"
        enr.application_id, enr.course, enr.branch, enr.batch = a.id, a.course, d.branch, d.batch
        enr.joining_date, enr.status, enr.drop_reason = payload.joining_date, "active", None
        enr.enrolled_on = datetime.now(timezone.utc)
        set_stage(db, t, p, "enrolled", current_user.id, f"Enrolled via {a.application_number}", forward_only=False)
        db.flush()
        u = db.query(User).filter(User.id == p.user_id).first()
        out = {"message": "Student enrolled successfully", "enrollment": ser_enrollment(enr),
               "student": student_response(p, u, d, enr)}
        db.commit()
        return out
    except Exception:
        db.rollback()
        raise


@router.get("/enrolled")
def list_enrolled(
    batch: Optional[str] = None, branch: Optional[str] = None, course: Optional[str] = None,
    fee_status: Optional[Literal["pending", "partial", "cleared"]] = None, search: Optional[str] = None,
    limit: int = Query(default=1000, ge=1, le=5000), offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db), current_user: User = Depends(require_read),
):
    t = get_tenant_id(current_user)
    D = StudentManagementDetail
    q = (db.query(StudentProfile, User, D, SmEnrollment)
         .join(User, User.id == StudentProfile.user_id)
         .join(D, D.student_profile_id == StudentProfile.id)
         .join(SmEnrollment, SmEnrollment.student_profile_id == StudentProfile.id)
         .filter(StudentProfile.tenant_id == t, D.stage == "enrolled"))
    if batch:
        q = q.filter(func.lower(D.batch) == batch.strip().lower())
    if branch:
        q = q.filter(func.lower(D.branch) == branch.strip().lower())
    if course:
        q = q.filter(func.lower(D.course) == course.strip().lower())
    if fee_status == "cleared":
        q = q.filter(D.fee_total > 0, D.fee_paid >= D.fee_total)
    elif fee_status == "partial":
        q = q.filter(D.fee_paid > 0, D.fee_paid < D.fee_total)
    elif fee_status == "pending":
        q = q.filter(D.fee_paid <= 0)
    if search and search.strip():
        s = f"%{search.strip().lower()}%"
        q = q.filter(or_(func.lower(User.full_name).like(s), User.phone.like(f"%{search.strip()}%"),
                         func.lower(SmEnrollment.enrollment_number).like(s)))
    total = q.count()
    rows = q.order_by(SmEnrollment.enrolled_on.desc()).offset(offset).limit(limit).all()
    return {"total": total, "students": [
        {**student_response(p, u, d, e), "joining_date": _iso(e.joining_date), "enrolled_on": _iso(e.enrolled_on),
         "enrollment_status": e.status, "fee": fee_summary(d)} for p, u, d, e in rows]}


@router.get("/enrolled/stats")
def enrolled_stats(db: Session = Depends(get_db), current_user: User = Depends(require_read)):
    t = get_tenant_id(current_user)
    D = StudentManagementDetail
    base = db.query(D).filter(D.tenant_id == t, D.stage == "enrolled")
    fee = db.query(func.coalesce(func.sum(D.fee_total), 0), func.coalesce(func.sum(D.fee_paid), 0)).filter(
        D.tenant_id == t, D.stage == "enrolled").first()
    by_batch = db.query(D.batch, func.count(D.id)).filter(D.tenant_id == t, D.stage == "enrolled").group_by(D.batch).all()
    by_course = db.query(D.course, func.count(D.id)).filter(D.tenant_id == t, D.stage == "enrolled").group_by(D.course).all()
    return {"total_enrolled": base.count(), "fee_total": float(fee[0]), "fee_collected": float(fee[1]),
            "fee_pending": float(fee[0] - fee[1]),
            "fee_cleared_students": base.filter(D.fee_total > 0, D.fee_paid >= D.fee_total).count(),
            "by_batch": [{"batch": b or "Unassigned", "count": c} for b, c in by_batch],
            "by_course": [{"course": c or "Unassigned", "count": n} for c, n in by_course]}


@router.patch("/students/{student_id}/enrollment")
def update_enrollment(student_id: int, payload: EnrollmentUpdate, db: Session = Depends(get_db),
                      current_user: User = Depends(require_update)):
    t = get_tenant_id(current_user)
    p = get_student_or_404(db, t, student_id)
    d = get_or_create_detail(db, t, p)
    enr = db.query(SmEnrollment).filter(SmEnrollment.student_profile_id == p.id, SmEnrollment.tenant_id == t).first()
    if not enr or enr.status == "dropped":
        raise HTTPException(status_code=404, detail="Student is not enrolled")
    ch = payload.model_dump(exclude_unset=True)
    try:
        for k in ("batch", "branch", "joining_date"):
            if k in ch:
                setattr(enr, k, ch[k])
        if "batch" in ch:
            d.batch = ch["batch"]
        if "branch" in ch:
            d.branch = ch["branch"]
        if ch.get("status"):
            enr.status = ch["status"]
        for k in ("attendance", "last_score"):
            if k in ch:
                setattr(d, k, ch[k])
        db.flush()
        out = ser_enrollment(enr)
        db.commit()
        return {**out, "attendance": d.attendance, "last_score": d.last_score}
    except Exception:
        db.rollback()
        raise


@router.get("/students/{student_id}/payments")
def list_payments(student_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_read)):
    t = get_tenant_id(current_user)
    p = get_student_or_404(db, t, student_id)
    d = get_or_create_detail(db, t, p)
    rows = db.query(SmFeePayment).filter(SmFeePayment.tenant_id == t, SmFeePayment.student_profile_id == p.id
                                         ).order_by(SmFeePayment.paid_on.desc(), SmFeePayment.id.desc()).all()
    db.commit()
    return {"fee": fee_summary(d), "payments": [
        {"id": r.id, "receipt_number": r.receipt_number, "amount": _f(r.amount), "mode": r.mode,
         "reference": r.reference, "paid_on": _iso(r.paid_on), "note": r.note} for r in rows]}


@router.post("/students/{student_id}/payments")
def add_payment(student_id: int, payload: PaymentIn, db: Session = Depends(get_db),
                current_user: User = Depends(require_create)):
    t = get_tenant_id(current_user)
    p = get_student_or_404(db, t, student_id)
    d = (db.query(StudentManagementDetail).filter(StudentManagementDetail.student_profile_id == p.id,
                                                  StudentManagementDetail.tenant_id == t).with_for_update().first())
    if d is None:
        d = get_or_create_detail(db, t, p)
    if d.stage == "dropped":
        raise HTTPException(status_code=400, detail="Student is dropped")
    total, paid = d.fee_total or 0, d.fee_paid or 0
    if total <= 0:
        raise HTTPException(status_code=400, detail="Set the total fee before recording a payment")
    if payload.amount > total - paid + 1e-9:
        raise HTTPException(status_code=400, detail=f"Amount exceeds pending fee ({total - paid})")
    try:
        r = SmFeePayment(tenant_id=t, student_profile_id=p.id, receipt_number=_next_receipt(db, t),
                         amount=payload.amount, mode=payload.mode, reference=payload.reference,
                         paid_on=payload.paid_on or date.today(), note=payload.note, received_by=current_user.id)
        db.add(r)
        d.fee_paid = round(paid + payload.amount, 2)
        db.flush()
        out = {"message": "Payment recorded", "receipt_number": r.receipt_number, "amount": payload.amount,
               "fee": fee_summary(d)}
        db.commit()
        return out
    except Exception:
        db.rollback()
        raise


@router.post("/students/{student_id}/fee-reminder")
def create_fee_reminder(student_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_update)):
    t = get_tenant_id(current_user)
    s = get_student_or_404(db, t, student_id)
    try:
        d = get_or_create_detail(db, t, s)
        pending = max(0, (d.fee_total or 0) - (d.fee_paid or 0))
        if pending <= 0:
            raise HTTPException(status_code=400, detail="No pending fee for this student")
        if db.query(StudentFeeReminder.id).filter(
                StudentFeeReminder.tenant_id == t, StudentFeeReminder.student_profile_id == s.id,
                StudentFeeReminder.status == "queued").first():
            raise HTTPException(status_code=409, detail="A fee reminder is already queued for this student")
        r = StudentFeeReminder(tenant_id=t, student_profile_id=s.id, requested_by=current_user.id,
                               status="queued", message=f"Pending fee amount: {pending}")
        db.add(r)
        db.flush()
        out = {"message": "Fee reminder queued successfully", "reminder_id": r.id, "status": r.status,
               "pending_amount": float(pending)}
        db.commit()
        return out
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise