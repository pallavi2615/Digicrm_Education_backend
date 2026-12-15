from datetime import datetime, date
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import func, desc

from app.db.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.models.student import StudentProfile
from app.models.student_management import StudentManagementDetail, StudentApplication
from app.models.student_mgmt_ext import SmEnrollment, SmFeePayment
from app.models.student_parent_portal import (
    ParentStudentLink, StudentPortalAttendance, StudentPortalResult, StudentPortalCertificate,
)
from app.models.ticket import Ticket, TicketMessage
from app.models.notification import Notification
from app.schemas.student_parent_portal import (
    ParentStudentLinkCreate, AttendanceCreate, ResultCreate, CertificateCreate,
    PortalTicketCreate, PortalTicketMessageCreate,
)

router = APIRouter(prefix="/student-parent-portal", tags=["Student & Parent Portal"])
PARENT_ROLES = {"parent"}
STUDENT_ROLES = {"student"}
STAFF_ROLES = {"admin", "tenant_admin", "super_admin", "owner", "manager"}


def _tenant(user: User) -> int:
    if not user.tenant_id:
        raise HTTPException(403, "User is not associated with an institution")
    return user.tenant_id


def _profile_for_user(db: Session, user: User) -> StudentProfile:
    p = db.query(StudentProfile).filter(
        StudentProfile.user_id == user.id,
        StudentProfile.tenant_id == _tenant(user),
    ).first()
    if not p:
        raise HTTPException(404, "Student profile not found")
    return p


def _authorized_student(db: Session, user: User, student_id: int) -> StudentProfile:
    tenant_id = _tenant(user)
    if user.role in STUDENT_ROLES:
        p = _profile_for_user(db, user)
        if p.id != student_id:
            raise HTTPException(403, "You can only access your own student information")
        return p
    if user.role in PARENT_ROLES:
        link = db.query(ParentStudentLink).filter(
            ParentStudentLink.tenant_id == tenant_id,
            ParentStudentLink.parent_user_id == user.id,
            ParentStudentLink.student_profile_id == student_id,
            ParentStudentLink.is_active.is_(True),
        ).first()
        if not link:
            raise HTTPException(403, "This student is not linked to your parent account")
    else:
        raise HTTPException(403, "Student/parent portal access only")
    p = db.query(StudentProfile).filter(
        StudentProfile.id == student_id, StudentProfile.tenant_id == tenant_id
    ).first()
    if not p:
        raise HTTPException(404, "Student not found")
    return p


def _student_user(db: Session, p: StudentProfile):
    return db.query(User).filter(User.id == p.user_id).first()


def _profile_response(db: Session, p: StudentProfile):
    u = _student_user(db, p)
    d = db.query(StudentManagementDetail).filter(
        StudentManagementDetail.tenant_id == p.tenant_id,
        StudentManagementDetail.student_profile_id == p.id,
    ).first()
    e = db.query(SmEnrollment).filter(
        SmEnrollment.tenant_id == p.tenant_id,
        SmEnrollment.student_profile_id == p.id,
    ).first()
    a = db.query(StudentApplication).filter(
        StudentApplication.tenant_id == p.tenant_id,
        StudentApplication.student_profile_id == p.id,
    ).order_by(desc(StudentApplication.created_at)).first()
    return {
        "student_id": p.id,
        "student_number": p.student_number,
        "full_name": u.full_name if u else None,
        "email": u.email if u else None,
        "phone": u.phone if u else None,
        "date_of_birth": p.date_of_birth,
        "gender": p.gender,
        "address": p.address,
        "city": p.city,
        "state": p.state,
        "guardian_name": p.guardian_name,
        "guardian_relationship": p.guardian_relationship,
        "guardian_phone": p.guardian_phone,
        "guardian_email": p.guardian_email,
        "student_status": p.student_status,
        "admission": ({
            "application_number": a.application_number,
            "status": a.status,
            "applied_on": a.applied_on,
            "course": a.course,
            "branch": a.branch,
            "scholarship": a.scholarship,
        } if a else None),
        "enrollment": ({
            "enrollment_number": e.enrollment_number,
            "course": e.course,
            "branch": e.branch,
            "batch": e.batch,
            "joining_date": e.joining_date,
            "status": e.status,
        } if e else None),
        "course_information": ({
            "course": (e.course if e and e.course else (d.course if d else None)),
            "branch": (e.branch if e and e.branch else (d.branch if d else None)),
            "batch": (e.batch if e and e.batch else (d.batch if d else None)),
        }),
    }


def _fee_response(db: Session, p: StudentProfile):
    d = db.query(StudentManagementDetail).filter(
        StudentManagementDetail.tenant_id == p.tenant_id,
        StudentManagementDetail.student_profile_id == p.id,
    ).first()
    payments = db.query(SmFeePayment).filter(
        SmFeePayment.tenant_id == p.tenant_id,
        SmFeePayment.student_profile_id == p.id,
    ).order_by(desc(SmFeePayment.paid_on), desc(SmFeePayment.id)).all()
    total = float(d.fee_total or 0) if d else 0.0
    paid_from_detail = float(d.fee_paid or 0) if d else 0.0
    paid_from_receipts = sum(float(x.amount or 0) for x in payments)
    paid = paid_from_detail if paid_from_detail else paid_from_receipts
    return {
        "fee_total": total,
        "fee_paid": paid,
        "fee_due": max(total - paid, 0),
        "payments": [{
            "id": x.id, "receipt_number": x.receipt_number, "amount": float(x.amount),
            "mode": x.mode, "reference": x.reference, "paid_on": x.paid_on, "note": x.note,
        } for x in payments],
    }


@router.get("/me")
def my_portal(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role not in STUDENT_ROLES:
        raise HTTPException(403, "Student account required")
    p = _profile_for_user(db, user)
    return _profile_response(db, p)


@router.get("/students")
def parent_students(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role not in PARENT_ROLES:
        raise HTTPException(403, "Parent account required")
    rows = (db.query(StudentProfile).join(ParentStudentLink,
             ParentStudentLink.student_profile_id == StudentProfile.id)
            .filter(ParentStudentLink.tenant_id == _tenant(user),
                    ParentStudentLink.parent_user_id == user.id,
                    ParentStudentLink.is_active.is_(True),
                    StudentProfile.tenant_id == _tenant(user)).all())
    return {"students": [_profile_response(db, p) for p in rows], "total": len(rows)}


@router.get("/students/{student_id}/profile")
def student_profile(student_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _profile_response(db, _authorized_student(db, user, student_id))


@router.get("/students/{student_id}/fees")
def student_fees(student_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = _authorized_student(db, user, student_id)
    return _fee_response(db, p)


@router.get("/students/{student_id}/receipts/{payment_id}")
def payment_receipt(payment_id: int, student_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = _authorized_student(db, user, student_id)
    r = db.query(SmFeePayment).filter(
        SmFeePayment.id == payment_id, SmFeePayment.tenant_id == p.tenant_id,
        SmFeePayment.student_profile_id == p.id,
    ).first()
    if not r:
        raise HTTPException(404, "Payment receipt not found")
    return {"receipt_number": r.receipt_number, "student_number": p.student_number,
            "amount": float(r.amount), "mode": r.mode, "reference": r.reference,
            "paid_on": r.paid_on, "note": r.note, "message": "Receipt details. Generate/download PDF on frontend or add your institution PDF template."}


@router.get("/students/{student_id}/attendance")
def attendance(student_id: int, start_date: date = Query(None), end_date: date = Query(None),
               user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = _authorized_student(db, user, student_id)
    q = db.query(StudentPortalAttendance).filter(
        StudentPortalAttendance.tenant_id == p.tenant_id,
        StudentPortalAttendance.student_profile_id == p.id)
    if start_date: q = q.filter(StudentPortalAttendance.attendance_date >= start_date)
    if end_date: q = q.filter(StudentPortalAttendance.attendance_date <= end_date)
    rows = q.order_by(desc(StudentPortalAttendance.attendance_date)).all()
    counts = {k: sum(1 for x in rows if x.status == k) for k in ["present", "absent", "late", "leave"]}
    marked = len(rows)
    return {"summary": {**counts, "total": marked,
                        "attendance_percentage": round((counts["present"] + counts["late"]) * 100 / marked, 2) if marked else 0},
            "records": [{"id": x.id, "date": x.attendance_date, "status": x.status,
                         "subject": x.subject, "remarks": x.remarks} for x in rows]}


@router.get("/students/{student_id}/results")
def results(student_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = _authorized_student(db, user, student_id)
    rows = db.query(StudentPortalResult).filter(
        StudentPortalResult.tenant_id == p.tenant_id,
        StudentPortalResult.student_profile_id == p.id,
        StudentPortalResult.result_status == "published").order_by(desc(StudentPortalResult.published_at), desc(StudentPortalResult.id)).all()
    return {"results": [{"id": x.id, "exam_name": x.exam_name, "subject": x.subject,
                          "academic_year": x.academic_year, "semester": x.semester,
                          "marks_obtained": float(x.marks_obtained) if x.marks_obtained is not None else None,
                          "maximum_marks": float(x.maximum_marks) if x.maximum_marks is not None else None,
                          "grade": x.grade, "published_at": x.published_at} for x in rows], "total": len(rows)}


@router.get("/students/{student_id}/certificates")
def certificates(student_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = _authorized_student(db, user, student_id)
    rows = db.query(StudentPortalCertificate).filter(
        StudentPortalCertificate.tenant_id == p.tenant_id,
        StudentPortalCertificate.student_profile_id == p.id,
        StudentPortalCertificate.is_published.is_(True)).order_by(desc(StudentPortalCertificate.issued_on)).all()
    return {"certificates": [{"id": x.id, "certificate_name": x.certificate_name,
                               "certificate_number": x.certificate_number, "file_name": x.file_name,
                               "file_url": x.file_url, "issued_on": x.issued_on} for x in rows], "total": len(rows)}


@router.get("/notifications")
def portal_notifications(skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200),
                         user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = db.query(Notification).filter(Notification.user_id == user.id)
    total = q.count()
    rows = q.order_by(desc(Notification.created_at)).offset(skip).limit(limit).all()
    return {"data": [{"id": x.id, "type": x.type, "title": x.title, "message": x.message,
                       "is_read": x.is_read, "action_url": x.action_url, "created_at": x.created_at} for x in rows],
            "total": total, "unread": q.filter(Notification.is_read.is_(False)).count(), "skip": skip, "limit": limit}


@router.post("/support-tickets", status_code=201)
def create_support_ticket(payload: PortalTicketCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role not in STUDENT_ROLES | PARENT_ROLES:
        raise HTTPException(403, "Student/parent account required")
    tenant_id = _tenant(user)
    student_profile = _profile_for_user(db, user) if user.role in STUDENT_ROLES else None
    if user.role in PARENT_ROLES:
        linked = db.query(ParentStudentLink).filter(ParentStudentLink.tenant_id == tenant_id,
            ParentStudentLink.parent_user_id == user.id, ParentStudentLink.is_active.is_(True)).first()
        if not linked: raise HTTPException(403, "No active student is linked to this parent account")
        student_profile = db.query(StudentProfile).filter(StudentProfile.id == linked.student_profile_id).first()
    ticket = Ticket(tenant_id=tenant_id, subject=payload.subject, description=payload.description,
        ticket_number=f"STU-{tenant_id}-{uuid4().hex[:8].upper()}", requester_name=user.full_name,
        requester_email=user.email, requester_phone=user.phone, status="open", priority=payload.priority,
        urgency=payload.priority, category=payload.category, created_by=user.id,
        tags=["student_portal"], custom_fields={"student_profile_id": student_profile.id if student_profile else None,
                                                "submitted_by_role": user.role})
    db.add(ticket); db.commit(); db.refresh(ticket)
    return {"id": ticket.id, "ticket_number": ticket.ticket_number, "subject": ticket.subject,
            "status": ticket.status, "priority": ticket.priority, "created_at": ticket.created_at}


@router.get("/support-tickets")
def my_support_tickets(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.query(Ticket).filter(Ticket.tenant_id == _tenant(user), Ticket.created_by == user.id,
        Ticket.tags.contains(["student_portal"])).order_by(desc(Ticket.created_at)).all()
    return {"tickets": [{"id": x.id, "ticket_number": x.ticket_number, "subject": x.subject,
                          "status": x.status, "priority": x.priority, "created_at": x.created_at} for x in rows], "total": len(rows)}


@router.post("/support-tickets/{ticket_id}/messages", status_code=201)
def reply_support_ticket(ticket_id: int, payload: PortalTicketMessageCreate,
                         user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id, Ticket.tenant_id == _tenant(user),
        Ticket.created_by == user.id, Ticket.tags.contains(["student_portal"])).first()
    if not ticket: raise HTTPException(404, "Support ticket not found")
    msg = TicketMessage(ticket_id=ticket.id, sender_id=user.id, sender_type=user.role,
        sender_name=user.full_name, sender_email=user.email, message=payload.message, is_internal=False)
    db.add(msg); db.commit(); db.refresh(msg)
    return {"id": msg.id, "ticket_id": ticket.id, "message": msg.message, "created_at": msg.created_at}


# Staff-only data entry and parent linking endpoints. These do not change existing student-management APIs.
@router.post("/admin/parent-links", status_code=201)
def create_parent_link(payload: ParentStudentLinkCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tenant_id = _tenant(user)
    if user.role not in STAFF_ROLES: raise HTTPException(403, "Staff access required")
    parent = db.query(User).filter(User.id == payload.parent_user_id, User.tenant_id == tenant_id, User.role == "parent").first()
    student = db.query(StudentProfile).filter(StudentProfile.id == payload.student_profile_id, StudentProfile.tenant_id == tenant_id).first()
    if not parent: raise HTTPException(404, "Parent user not found in this institution")
    if not student: raise HTTPException(404, "Student not found in this institution")
    link = db.query(ParentStudentLink).filter(ParentStudentLink.tenant_id == tenant_id,
        ParentStudentLink.parent_user_id == parent.id, ParentStudentLink.student_profile_id == student.id).first()
    if link:
        link.relationship = payload.relationship; link.is_active = True
    else:
        link = ParentStudentLink(tenant_id=tenant_id, parent_user_id=parent.id,
            student_profile_id=student.id, relationship=payload.relationship, is_active=True)
        db.add(link)
    db.commit(); db.refresh(link)
    return {"id": link.id, "parent_user_id": link.parent_user_id, "student_profile_id": link.student_profile_id,
            "relationship": link.relationship, "is_active": link.is_active}


@router.post("/admin/students/{student_id}/attendance", status_code=201)
def mark_attendance(student_id: int, payload: AttendanceCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tenant_id = _tenant(user)
    if user.role not in STAFF_ROLES: raise HTTPException(403, "Staff access required")
    p = db.query(StudentProfile).filter(StudentProfile.id == student_id, StudentProfile.tenant_id == tenant_id).first()
    if not p: raise HTTPException(404, "Student not found")
    row = db.query(StudentPortalAttendance).filter(StudentPortalAttendance.tenant_id == tenant_id,
        StudentPortalAttendance.student_profile_id == p.id, StudentPortalAttendance.attendance_date == payload.attendance_date,
        StudentPortalAttendance.subject == payload.subject).first()
    if row:
        row.status = payload.status; row.remarks = payload.remarks; row.marked_by = user.id
    else:
        row = StudentPortalAttendance(tenant_id=tenant_id, student_profile_id=p.id,
            attendance_date=payload.attendance_date, status=payload.status, subject=payload.subject,
            remarks=payload.remarks, marked_by=user.id); db.add(row)
    db.commit(); db.refresh(row)
    return {"id": row.id, "student_profile_id": p.id, "date": row.attendance_date, "status": row.status}


@router.post("/admin/students/{student_id}/results", status_code=201)
def add_result(student_id: int, payload: ResultCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tenant_id = _tenant(user)
    if user.role not in STAFF_ROLES: raise HTTPException(403, "Staff access required")
    p = db.query(StudentProfile).filter(StudentProfile.id == student_id, StudentProfile.tenant_id == tenant_id).first()
    if not p: raise HTTPException(404, "Student not found")
    if payload.marks_obtained is not None and payload.maximum_marks is not None and payload.marks_obtained > payload.maximum_marks:
        raise HTTPException(422, "marks_obtained cannot exceed maximum_marks")
    row = StudentPortalResult(tenant_id=tenant_id, student_profile_id=p.id, **payload.model_dump())
    if row.result_status == "published" and not row.published_at: row.published_at = datetime.utcnow()
    db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id, "exam_name": row.exam_name, "subject": row.subject, "result_status": row.result_status}


@router.post("/admin/students/{student_id}/certificates", status_code=201)
def add_certificate(student_id: int, payload: CertificateCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tenant_id = _tenant(user)
    if user.role not in STAFF_ROLES: raise HTTPException(403, "Staff access required")
    p = db.query(StudentProfile).filter(StudentProfile.id == student_id, StudentProfile.tenant_id == tenant_id).first()
    if not p: raise HTTPException(404, "Student not found")
    row = StudentPortalCertificate(tenant_id=tenant_id, student_profile_id=p.id, **payload.model_dump())
    db.add(row); db.commit(); db.refresh(row)
    return {"id": row.id, "certificate_name": row.certificate_name, "file_url": row.file_url}
