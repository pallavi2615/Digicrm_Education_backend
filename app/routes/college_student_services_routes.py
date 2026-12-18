from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from sqlalchemy import func

from app.db.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.models.college import College, CollegeUser
from app.models.college_course import CollegeProgram
from app.models.college_academic import CollegeAcademicSession
from app.models.college_student import CollegeStudent
from app.models.student_mgmt_ext import SmFeePayment
from app.models.college_student_services import (
    CollegeBatch, CollegeFeeStructure, CollegeStudentFee,
    CollegeScholarship, CollegeStudentScholarship,
)
from app.schemas.college_student_services import (
    BatchCreate, BatchUpdate, BatchAssignStudent,
    FeeStructureCreate, FeeStructureUpdate, AssignFee, FeePaymentCreate,
    ScholarshipCreate, ScholarshipUpdate, StudentScholarshipApply,
    ScholarshipDecision,
)

router = APIRouter(prefix="/college", tags=["College Enrollment, Fees & Scholarship"])


def get_college_or_404(db: Session, college_id: int, user: User):
    q = db.query(College).filter(College.id == college_id)
    if user.role != "super_admin":
        if not user.tenant_id:
            raise HTTPException(403, "Tenant not found")
        q = q.filter(College.tenant_id == user.tenant_id)
    college = q.first()
    if not college:
        raise HTTPException(404, "College not found")
    if user.role not in ("super_admin", "admin"):
        assigned = db.query(CollegeUser.id).filter(
            CollegeUser.college_id == college.id,
            CollegeUser.tenant_id == college.tenant_id,
            CollegeUser.user_id == user.id,
        ).first()
        if not assigned:
            raise HTTPException(404, "College not found")
    return college


def get_college_student_or_404(db: Session, student_id: int, user: User):
    q = db.query(CollegeStudent).filter(CollegeStudent.id == student_id)
    if user.role != "super_admin":
        if not user.tenant_id:
            raise HTTPException(403, "Tenant not found")
        q = q.filter(CollegeStudent.tenant_id == user.tenant_id)
    student = q.first()
    if not student:
        raise HTTPException(404, "College student not found")
    get_college_or_404(db, student.college_id, user)
    return student


def validate_program_session(db, college, program_id, session_id):
    if program_id is not None:
        ok = db.query(CollegeProgram.id).filter(
            CollegeProgram.id == program_id,
            CollegeProgram.tenant_id == college.tenant_id,
            CollegeProgram.college_id == college.id,
        ).first()
        if not ok:
            raise HTTPException(404, "College program not found")
    if session_id is not None:
        ok = db.query(CollegeAcademicSession.id).filter(
            CollegeAcademicSession.id == session_id,
            CollegeAcademicSession.tenant_id == college.tenant_id,
            CollegeAcademicSession.college_id == college.id,
        ).first()
        if not ok:
            raise HTTPException(404, "Academic session not found")


# ---------------- Enrollment & Batch Management ----------------

@router.get("/enrollments")
def list_college_enrollments(
    college_id: int = Query(gt=0),
    academic_session_id: int | None = Query(default=None, gt=0),
    program_id: int | None = Query(default=None, gt=0),
    batch_name: str | None = None,
    student_status: str | None = None,
    skip: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user),
):
    college = get_college_or_404(db, college_id, current_user)
    q = db.query(CollegeStudent).filter(
        CollegeStudent.tenant_id == college.tenant_id,
        CollegeStudent.college_id == college.id,
    )
    if academic_session_id:
        q = q.filter(CollegeStudent.academic_session_id == academic_session_id)
    if program_id:
        q = q.filter(CollegeStudent.program_id == program_id)
    if batch_name:
        q = q.filter(CollegeStudent.batch_name == batch_name)
    if student_status:
        q = q.filter(CollegeStudent.student_status == student_status)
    rows = q.order_by(CollegeStudent.id.desc()).offset(skip).limit(limit).all()
    return {"total": q.count(), "items": rows}


@router.get("/enrollments/{college_student_id}")
def get_college_enrollment(
    college_student_id: int, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    student = get_college_student_or_404(db, college_student_id, current_user)
    return student


@router.post("/batches", status_code=201)
def create_college_batch(
    payload: BatchCreate, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    college = get_college_or_404(db, payload.college_id, current_user)
    validate_program_session(db, college, payload.program_id, payload.academic_session_id)
    if payload.start_date and payload.end_date and payload.end_date < payload.start_date:
        raise HTTPException(400, "end_date cannot be before start_date")
    obj = CollegeBatch(**payload.model_dump(), tenant_id=college.tenant_id, created_by=current_user.id)
    db.add(obj)
    try:
        db.commit()
        db.refresh(obj)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Batch code already exists for this college")
    return obj


@router.get("/batches")
def list_college_batches(
    college_id: int = Query(gt=0), academic_session_id: int | None = Query(default=None, gt=0),
    program_id: int | None = Query(default=None, gt=0), is_active: bool | None = None,
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user),
):
    college = get_college_or_404(db, college_id, current_user)
    q = db.query(CollegeBatch).filter(CollegeBatch.tenant_id == college.tenant_id, CollegeBatch.college_id == college.id)
    if academic_session_id is not None:
        q = q.filter(CollegeBatch.academic_session_id == academic_session_id)
    if program_id is not None:
        q = q.filter(CollegeBatch.program_id == program_id)
    if is_active is not None:
        q = q.filter(CollegeBatch.is_active == is_active)
    return q.order_by(CollegeBatch.id.desc()).all()


@router.patch("/batches/{batch_id}")
def update_college_batch(
    batch_id: int, payload: BatchUpdate, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    batch = db.query(CollegeBatch).filter(CollegeBatch.id == batch_id).first()
    if not batch:
        raise HTTPException(404, "Batch not found")
    college = get_college_or_404(db, batch.college_id, current_user)
    data = payload.model_dump(exclude_unset=True)
    validate_program_session(db, college, data.get("program_id", batch.program_id), data.get("academic_session_id", batch.academic_session_id))
    start = data.get("start_date", batch.start_date)
    end = data.get("end_date", batch.end_date)
    if start and end and end < start:
        raise HTTPException(400, "end_date cannot be before start_date")
    for key, value in data.items():
        setattr(batch, key, value)
    batch.updated_by = current_user.id
    db.commit()
    db.refresh(batch)
    return batch


@router.post("/batches/{batch_id}/assign-student")
def assign_student_to_batch(
    batch_id: int, payload: BatchAssignStudent, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    batch = db.query(CollegeBatch).filter(CollegeBatch.id == batch_id).first()
    if not batch:
        raise HTTPException(404, "Batch not found")
    get_college_or_404(db, batch.college_id, current_user)
    if not batch.is_active:
        raise HTTPException(400, "Cannot assign student to an inactive batch")
    student = get_college_student_or_404(db, payload.college_student_id, current_user)
    if student.college_id != batch.college_id or student.tenant_id != batch.tenant_id:
        raise HTTPException(400, "Student and batch must belong to the same college")
    if batch.program_id and student.program_id != batch.program_id:
        raise HTTPException(400, "Student program does not match batch program")
    if batch.academic_session_id and student.academic_session_id != batch.academic_session_id:
        raise HTTPException(400, "Student academic session does not match batch session")
    current_count = db.query(CollegeStudent.id).filter(
        CollegeStudent.tenant_id == batch.tenant_id,
        CollegeStudent.college_id == batch.college_id,
        CollegeStudent.batch_name == batch.batch_name,
        CollegeStudent.id != student.id,
    ).count()
    if batch.capacity and current_count >= batch.capacity:
        raise HTTPException(400, "Batch capacity is full")
    old_batch = student.batch_name
    student.batch_name = batch.batch_name
    if batch.section:
        student.section = batch.section
    db.commit()
    return {"message": "Student assigned to batch successfully", "college_student_id": student.id, "old_batch": old_batch, "batch_id": batch.id, "batch_name": batch.batch_name}


@router.get("/batches/{batch_id}/students")
def list_batch_students(
    batch_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user),
):
    batch = db.query(CollegeBatch).filter(CollegeBatch.id == batch_id).first()
    if not batch:
        raise HTTPException(404, "Batch not found")
    get_college_or_404(db, batch.college_id, current_user)
    return db.query(CollegeStudent).filter(
        CollegeStudent.tenant_id == batch.tenant_id,
        CollegeStudent.college_id == batch.college_id,
        CollegeStudent.batch_name == batch.batch_name,
    ).order_by(CollegeStudent.id.desc()).all()


# ---------------- Fees & Payment Management ----------------

@router.post("/fee-structures", status_code=201)
def create_fee_structure(
    payload: FeeStructureCreate, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    college = get_college_or_404(db, payload.college_id, current_user)
    validate_program_session(db, college, payload.program_id, payload.academic_session_id)
    obj = CollegeFeeStructure(**payload.model_dump(), tenant_id=college.tenant_id, created_by=current_user.id)
    db.add(obj)
    try:
        db.commit()
        db.refresh(obj)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Fee code already exists for this college")
    return obj


@router.get("/fee-structures")
def list_fee_structures(
    college_id: int = Query(gt=0), program_id: int | None = Query(default=None, gt=0),
    academic_session_id: int | None = Query(default=None, gt=0), is_active: bool | None = None,
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user),
):
    college = get_college_or_404(db, college_id, current_user)
    q = db.query(CollegeFeeStructure).filter(CollegeFeeStructure.tenant_id == college.tenant_id, CollegeFeeStructure.college_id == college.id)
    if program_id is not None:
        q = q.filter((CollegeFeeStructure.program_id == program_id) | (CollegeFeeStructure.program_id.is_(None)))
    if academic_session_id is not None:
        q = q.filter((CollegeFeeStructure.academic_session_id == academic_session_id) | (CollegeFeeStructure.academic_session_id.is_(None)))
    if is_active is not None:
        q = q.filter(CollegeFeeStructure.is_active == is_active)
    return q.order_by(CollegeFeeStructure.id.desc()).all()


@router.patch("/fee-structures/{fee_structure_id}")
def update_fee_structure(
    fee_structure_id: int, payload: FeeStructureUpdate, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    obj = db.query(CollegeFeeStructure).filter(CollegeFeeStructure.id == fee_structure_id).first()
    if not obj:
        raise HTTPException(404, "Fee structure not found")
    get_college_or_404(db, obj.college_id, current_user)
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(obj, key, value)
    obj.updated_by = current_user.id
    db.commit()
    db.refresh(obj)
    return obj


@router.post("/students/{college_student_id}/fees", status_code=201)
def assign_fee_to_student(
    college_student_id: int, payload: AssignFee, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    student = get_college_student_or_404(db, college_student_id, current_user)
    structure = db.query(CollegeFeeStructure).filter(
        CollegeFeeStructure.id == payload.fee_structure_id,
        CollegeFeeStructure.tenant_id == student.tenant_id,
        CollegeFeeStructure.college_id == student.college_id,
        CollegeFeeStructure.is_active.is_(True),
    ).first()
    if not structure:
        raise HTTPException(404, "Active fee structure not found for this college")
    if structure.program_id and structure.program_id != student.program_id:
        raise HTTPException(400, "Fee structure does not match student's program")
    if structure.academic_session_id and structure.academic_session_id != student.academic_session_id:
        raise HTTPException(400, "Fee structure does not match student's academic session")
    amount = payload.amount if payload.amount is not None else structure.amount
    if payload.discount_amount > amount:
        raise HTTPException(400, "Discount cannot be greater than fee amount")
    obj = CollegeStudentFee(
        tenant_id=student.tenant_id, college_id=student.college_id,
        college_student_id=student.id, fee_structure_id=structure.id,
        amount=amount, discount_amount=payload.discount_amount,
        due_date=payload.due_date or structure.due_date,
        remarks=payload.remarks, created_by=current_user.id,
    )
    db.add(obj)
    try:
        db.commit()
        db.refresh(obj)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This fee structure is already assigned to this student")
    return obj


@router.get("/students/{college_student_id}/fee-summary")
def get_student_fee_summary(
    college_student_id: int, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    student = get_college_student_or_404(db, college_student_id, current_user)
    assignments = db.query(CollegeStudentFee).filter(
        CollegeStudentFee.tenant_id == student.tenant_id,
        CollegeStudentFee.college_student_id == student.id,
    ).all()
    total_fee = sum((Decimal(str(x.amount)) for x in assignments), Decimal("0.00"))
    discount = sum((Decimal(str(x.discount_amount or 0)) for x in assignments), Decimal("0.00"))
    scholarship = db.query(func.coalesce(func.sum(CollegeStudentScholarship.approved_amount), 0)).filter(
        CollegeStudentScholarship.tenant_id == student.tenant_id,
        CollegeStudentScholarship.college_student_id == student.id,
        CollegeStudentScholarship.status == "approved",
    ).scalar() or 0
    paid = db.query(func.coalesce(func.sum(SmFeePayment.amount), 0)).filter(
        SmFeePayment.tenant_id == student.tenant_id,
        SmFeePayment.student_profile_id == student.student_profile_id,
    ).scalar() or 0
    net_fee = max(total_fee - discount - Decimal(str(scholarship)), Decimal("0.00"))
    balance = max(net_fee - Decimal(str(paid)), Decimal("0.00"))
    return {
        "college_student_id": student.id,
        "student_profile_id": student.student_profile_id,
        "currency": "INR",
        "total_fee": total_fee,
        "discount_amount": discount,
        "approved_scholarship": Decimal(str(scholarship)),
        "net_fee": net_fee,
        "total_paid": Decimal(str(paid)),
        "balance": balance,
        "fee_assignments": assignments,
    }


@router.get("/students/{college_student_id}/fee-assignments")
def list_student_fee_assignments(
    college_student_id: int, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    student = get_college_student_or_404(db, college_student_id, current_user)
    return db.query(CollegeStudentFee).filter(
        CollegeStudentFee.tenant_id == student.tenant_id,
        CollegeStudentFee.college_student_id == student.id,
    ).order_by(CollegeStudentFee.id.desc()).all()


@router.post("/students/{college_student_id}/fee-payments", status_code=201)
def record_college_fee_payment(
    college_student_id: int, payload: FeePaymentCreate,
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user),
):
    student = get_college_student_or_404(db, college_student_id, current_user)
    assignments = db.query(CollegeStudentFee).filter(
        CollegeStudentFee.tenant_id == student.tenant_id,
        CollegeStudentFee.college_student_id == student.id,
    ).all()
    if not assignments:
        raise HTTPException(400, "Assign fee structure to student before recording payment")
    total_fee = sum((Decimal(str(x.amount)) - Decimal(str(x.discount_amount or 0)) for x in assignments), Decimal("0.00"))
    scholarship = Decimal(str(db.query(func.coalesce(func.sum(CollegeStudentScholarship.approved_amount), 0)).filter(
        CollegeStudentScholarship.tenant_id == student.tenant_id,
        CollegeStudentScholarship.college_student_id == student.id,
        CollegeStudentScholarship.status == "approved",
    ).scalar() or 0))
    paid = Decimal(str(db.query(func.coalesce(func.sum(SmFeePayment.amount), 0)).filter(
        SmFeePayment.tenant_id == student.tenant_id,
        SmFeePayment.student_profile_id == student.student_profile_id,
    ).scalar() or 0))
    balance = max(total_fee - scholarship - paid, Decimal("0.00"))
    if payload.amount > balance:
        raise HTTPException(400, f"Payment exceeds outstanding balance ({balance})")
    receipt = f"CFR-{student.tenant_id}-{uuid4().hex[:10].upper()}"
    payment = SmFeePayment(
        tenant_id=student.tenant_id, student_profile_id=student.student_profile_id,
        receipt_number=receipt, amount=payload.amount, mode=payload.mode,
        reference=payload.reference, paid_on=payload.paid_on or date.today(),
        note=payload.note, received_by=current_user.id,
    )
    db.add(payment)
    db.flush()
    new_paid = paid + payload.amount
    for assignment in assignments:
        assigned_net = Decimal(str(assignment.amount)) - Decimal(str(assignment.discount_amount or 0))
        assignment.status = "paid" if new_paid >= total_fee else ("partial" if new_paid > 0 else "pending")
    db.commit()
    db.refresh(payment)
    return {"message": "Fee payment recorded successfully", "payment": payment, "balance_after_payment": max(balance - payload.amount, Decimal("0.00"))}


@router.get("/students/{college_student_id}/fee-payments")
def list_college_student_payments(
    college_student_id: int, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    student = get_college_student_or_404(db, college_student_id, current_user)
    return db.query(SmFeePayment).filter(
        SmFeePayment.tenant_id == student.tenant_id,
        SmFeePayment.student_profile_id == student.student_profile_id,
    ).order_by(SmFeePayment.id.desc()).all()


@router.get("/fee-payments/{payment_id}/receipt")
def get_college_fee_receipt(
    payment_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user),
):
    q = db.query(SmFeePayment).filter(SmFeePayment.id == payment_id)
    if current_user.role != "super_admin":
        if not current_user.tenant_id:
            raise HTTPException(403, "Tenant not found")
        q = q.filter(SmFeePayment.tenant_id == current_user.tenant_id)
    payment = q.first()
    if not payment:
        raise HTTPException(404, "Fee payment receipt not found")
    student = db.query(CollegeStudent).filter(
        CollegeStudent.tenant_id == payment.tenant_id,
        CollegeStudent.student_profile_id == payment.student_profile_id,
    ).first()
    if not student:
        raise HTTPException(404, "College student not found for this payment")
    get_college_or_404(db, student.college_id, current_user)
    return {"receipt_number": payment.receipt_number, "payment_id": payment.id,
            "college_student_id": student.id, "student_profile_id": payment.student_profile_id,
            "amount": payment.amount, "mode": payment.mode, "reference": payment.reference,
            "paid_on": payment.paid_on, "note": payment.note, "received_by": payment.received_by,
            "created_at": payment.created_at}


# ---------------- Scholarship Management ----------------

@router.post("/scholarships", status_code=201)
def create_scholarship(
    payload: ScholarshipCreate, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    college = get_college_or_404(db, payload.college_id, current_user)
    if payload.scholarship_type == "percentage" and payload.value > 100:
        raise HTTPException(400, "Percentage scholarship cannot exceed 100")
    obj = CollegeScholarship(**payload.model_dump(), tenant_id=college.tenant_id, created_by=current_user.id)
    db.add(obj)
    try:
        db.commit()
        db.refresh(obj)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Scholarship code already exists for this college")
    return obj


@router.get("/scholarships")
def list_scholarships(
    college_id: int = Query(gt=0), is_active: bool | None = None,
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user),
):
    college = get_college_or_404(db, college_id, current_user)
    q = db.query(CollegeScholarship).filter(CollegeScholarship.tenant_id == college.tenant_id, CollegeScholarship.college_id == college.id)
    if is_active is not None:
        q = q.filter(CollegeScholarship.is_active == is_active)
    return q.order_by(CollegeScholarship.id.desc()).all()


@router.patch("/scholarships/{scholarship_id}")
def update_scholarship(
    scholarship_id: int, payload: ScholarshipUpdate, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    obj = db.query(CollegeScholarship).filter(CollegeScholarship.id == scholarship_id).first()
    if not obj:
        raise HTTPException(404, "Scholarship not found")
    get_college_or_404(db, obj.college_id, current_user)
    data = payload.model_dump(exclude_unset=True)
    stype = data.get("scholarship_type", obj.scholarship_type)
    value = data.get("value", obj.value)
    if stype == "percentage" and value is not None and value > 100:
        raise HTTPException(400, "Percentage scholarship cannot exceed 100")
    for key, val in data.items():
        setattr(obj, key, val)
    obj.updated_by = current_user.id
    db.commit()
    db.refresh(obj)
    return obj


@router.post("/students/{college_student_id}/scholarships", status_code=201)
def apply_student_scholarship(
    college_student_id: int, payload: StudentScholarshipApply,
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user),
):
    student = get_college_student_or_404(db, college_student_id, current_user)
    scholarship = db.query(CollegeScholarship).filter(
        CollegeScholarship.id == payload.scholarship_id,
        CollegeScholarship.tenant_id == student.tenant_id,
        CollegeScholarship.college_id == student.college_id,
        CollegeScholarship.is_active.is_(True),
    ).first()
    if not scholarship:
        raise HTTPException(404, "Active scholarship not found for this college")
    obj = CollegeStudentScholarship(
        tenant_id=student.tenant_id, college_id=student.college_id,
        college_student_id=student.id, scholarship_id=scholarship.id,
        requested_amount=payload.requested_amount,
        application_note=payload.application_note, applied_by=current_user.id,
    )
    db.add(obj)
    try:
        db.commit()
        db.refresh(obj)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Student has already applied for this scholarship")
    return obj


@router.get("/students/{college_student_id}/scholarships")
def list_student_scholarships(
    college_student_id: int, db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    student = get_college_student_or_404(db, college_student_id, current_user)
    return db.query(CollegeStudentScholarship).filter(
        CollegeStudentScholarship.tenant_id == student.tenant_id,
        CollegeStudentScholarship.college_student_id == student.id,
    ).order_by(CollegeStudentScholarship.id.desc()).all()


@router.patch("/student-scholarships/{student_scholarship_id}/decision")
def decide_student_scholarship(
    student_scholarship_id: int, payload: ScholarshipDecision,
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user),
):
    obj = db.query(CollegeStudentScholarship).filter(CollegeStudentScholarship.id == student_scholarship_id).first()
    if not obj:
        raise HTTPException(404, "Student scholarship application not found")
    get_college_or_404(db, obj.college_id, current_user)
    if obj.status != "pending":
        raise HTTPException(400, "Only pending scholarship applications can be decided")
    if payload.status == "approved":
        scholarship = db.query(CollegeScholarship).filter(CollegeScholarship.id == obj.scholarship_id).first()
        if not scholarship or not scholarship.is_active:
            raise HTTPException(400, "Scholarship is inactive or unavailable")
        if scholarship.scholarship_type == "percentage":
            fee_total = db.query(func.coalesce(func.sum(CollegeStudentFee.amount), 0)).filter(
                CollegeStudentFee.tenant_id == obj.tenant_id,
                CollegeStudentFee.college_student_id == obj.college_student_id,
            ).scalar() or 0
            computed = Decimal(str(fee_total)) * Decimal(str(scholarship.value)) / Decimal("100")
            if scholarship.max_amount is not None:
                computed = min(computed, Decimal(str(scholarship.max_amount)))
            obj.approved_amount = min(computed, payload.approved_amount) if payload.approved_amount is not None else computed
        else:
            if payload.approved_amount is None:
                raise HTTPException(400, "approved_amount is required for fixed scholarship")
            amount = payload.approved_amount
            if scholarship.max_amount is not None:
                amount = min(amount, Decimal(str(scholarship.max_amount)))
            obj.approved_amount = amount
    else:
        obj.approved_amount = Decimal("0.00")
    obj.status = payload.status
    obj.decision_note = payload.decision_note
    obj.decided_by = current_user.id
    obj.decided_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(obj)
    return obj
