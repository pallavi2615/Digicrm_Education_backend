"""College Document & Eligibility Verification.

Student Management (SmApplicationDocument) is the single source of truth.
CollegeApplication.application_id points to StudentApplication.id, so college
verification reads and updates the same document rows uploaded in Student Management.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.models.college import College, CollegeUser
from app.models.college_application import (
    CollegeApplication,
    CollegeApplicationActivity,
)
from app.models.student_management import StudentApplication
from app.models.student_mgmt_ext import SmApplicationDocument
from app.schemas.college_application_document import CollegeApplicationDocumentVerify

router = APIRouter(
    prefix="/college",
    tags=["College Document & Eligibility Verification"],
)

STATUS_TO_STUDENT = {
    "pending": ["PENDING", "UPLOADED"],
    "approved": ["VERIFIED"],
    "rejected": ["REJECTED"],
    "reupload_required": ["REUPLOAD_REQUIRED"],
}
STUDENT_TO_COLLEGE = {
    "PENDING": "pending",
    "UPLOADED": "pending",
    "VERIFIED": "approved",
    "REJECTED": "rejected",
    "REUPLOAD_REQUIRED": "reupload_required",
}


def get_college_or_404(db: Session, college_id: int, user: User):
    query = db.query(College).filter(College.id == college_id)
    if user.role != "super_admin":
        if not user.tenant_id:
            raise HTTPException(status_code=403, detail="Tenant not found")
        query = query.filter(College.tenant_id == user.tenant_id)
    college = query.first()
    if not college:
        raise HTTPException(status_code=404, detail="College not found")
    if user.role not in ("super_admin", "admin"):
        assignment = db.query(CollegeUser).filter(
            CollegeUser.college_id == college.id,
            CollegeUser.tenant_id == college.tenant_id,
            CollegeUser.user_id == user.id,
        ).first()
        if not assignment:
            raise HTTPException(status_code=404, detail="College not found")
    return college


def get_college_application_or_404(db: Session, college_application_id: int, user: User):
    query = db.query(CollegeApplication).filter(CollegeApplication.id == college_application_id)
    if user.role != "super_admin":
        if not user.tenant_id:
            raise HTTPException(status_code=403, detail="Tenant not found")
        query = query.filter(CollegeApplication.tenant_id == user.tenant_id)
    application = query.first()
    if not application:
        raise HTTPException(status_code=404, detail="College application not found")
    get_college_or_404(db, application.college_id, user)
    return application


def get_document_and_application_or_404(db: Session, document_id: int, user: User):
    query = (
        db.query(SmApplicationDocument, CollegeApplication)
        .join(CollegeApplication, CollegeApplication.application_id == SmApplicationDocument.application_id)
        .filter(SmApplicationDocument.id == document_id)
    )
    if user.role != "super_admin":
        if not user.tenant_id:
            raise HTTPException(status_code=403, detail="Tenant not found")
        query = query.filter(
            SmApplicationDocument.tenant_id == user.tenant_id,
            CollegeApplication.tenant_id == user.tenant_id,
        )
    rows = query.order_by(CollegeApplication.id.asc()).all()
    for document, application in rows:
        try:
            get_college_or_404(db, application.college_id, user)
            return document, application
        except HTTPException:
            continue
    raise HTTPException(status_code=404, detail="Application document not found")


def serialize_document(document: SmApplicationDocument, application: CollegeApplication):
    return {
        "id": document.id,
        "tenant_id": document.tenant_id,
        "college_application_id": application.id,
        "application_id": document.application_id,
        "document_type": document.document_type,
        "document_name": document.file_name or document.document_type,
        "document_url": document.file_url,
        "file_name": document.file_name,
        "file_url": document.file_url,
        "document_number": None,
        "status": STUDENT_TO_COLLEGE.get((document.status or "PENDING").upper(), "pending"),
        "remarks": document.rejection_reason,
        "rejection_reason": document.rejection_reason,
        "uploaded_by": document.uploaded_by,
        "verified_by": document.verified_by,
        "verified_at": document.verified_at,
        "created_at": document.uploaded_at,
        "updated_at": document.verified_at or document.uploaded_at,
    }


def get_application_documents(db: Session, application: CollegeApplication, status=None, document_type=None):
    query = db.query(SmApplicationDocument).filter(
        SmApplicationDocument.tenant_id == application.tenant_id,
        SmApplicationDocument.application_id == application.application_id,
        SmApplicationDocument.file_url.isnot(None),
    )
    if status:
        normalized = status.strip().lower()
        allowed = STATUS_TO_STUDENT.get(normalized)
        if allowed:
            query = query.filter(SmApplicationDocument.status.in_(allowed))
        else:
            query = query.filter(SmApplicationDocument.status == status.upper())
    if document_type:
        query = query.filter(SmApplicationDocument.document_type.ilike(document_type.strip()))
    return query.order_by(SmApplicationDocument.uploaded_at.desc(), SmApplicationDocument.id.desc())

def auto_update_college_application_status(
    db: Session,
    application: CollegeApplication,
    performed_by: int,
):
    """
    Automatically approve CollegeApplication when all uploaded
    documents of the linked StudentApplication are VERIFIED.
    """

    documents = db.query(SmApplicationDocument).filter(
        SmApplicationDocument.tenant_id == application.tenant_id,
        SmApplicationDocument.application_id == application.application_id,
        SmApplicationDocument.file_url.isnot(None),
    ).all()

    # At least one uploaded document must exist.
    if not documents:
        return False

    # Every uploaded document must be VERIFIED.
    all_approved = all(
        (document.status or "").upper() == "VERIFIED"
        for document in documents
    )

    if not all_approved:
        return False

    # Never overwrite manually rejected or withdrawn applications.
    if application.review_status in ("rejected", "withdrawn"):
        return False

    # Already approved: no duplicate activity.
    if application.review_status == "approved":
        return False

    old_status = application.review_status

    application.review_status = "approved"
    application.updated_by = performed_by

    activity = CollegeApplicationActivity(
        tenant_id=application.tenant_id,
        college_application_id=application.id,
        action="application_auto_approved_documents_verified",
        old_status=old_status,
        new_status="approved",
        remarks=(
            "Application automatically approved because "
            "all uploaded student documents are verified."
        ),
        performed_by=performed_by,
    )

    db.add(activity)

    return True

# Upload is intentionally done only through Student Management. These legacy
# College upload URLs remain registered to give a clear response to old clients.
@router.post("/applications/{college_application_id}/documents/upload")
async def upload_application_document(college_application_id: int, current_user: User = Depends(get_current_user),
                                      db: Session = Depends(get_db)):
    get_college_application_or_404(db, college_application_id, current_user)
    raise HTTPException(status_code=409, detail="Upload this document from Student Management. College Verification is for review only.")


@router.post("/applications/documents")
def create_application_document(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    raise HTTPException(status_code=409, detail="Upload this document from Student Management. College Verification is for review only.")


@router.post("/applications/documents/{document_id}/reupload")
def reupload_application_document(document_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    get_document_and_application_or_404(db, document_id, current_user)
    raise HTTPException(status_code=409, detail="Re-upload this document from Student Management using the same document type.")


@router.get("/applications/{college_application_id}/documents")
def list_application_documents(
    college_application_id: int,
    status: str = Query(default=None),
    document_type: str = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    application = get_college_application_or_404(db, college_application_id, current_user)
    rows = get_application_documents(db, application, status, document_type).offset(skip).limit(limit).all()
    return [serialize_document(document, application) for document in rows]


@router.get("/applications/documents/{document_id}")
def get_application_document(document_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    document, application = get_document_and_application_or_404(db, document_id, current_user)
    return serialize_document(document, application)


@router.patch("/applications/documents/{document_id}/verify")
def verify_application_document(
    document_id: int,
    payload: CollegeApplicationDocumentVerify,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    document, application = get_document_and_application_or_404(
        db,
        document_id,
        current_user,
    )

    status = payload.status.strip().lower()
    remarks = (payload.remarks or "").strip() or None

    if status not in ("approved", "rejected", "reupload_required"):
        raise HTTPException(
            status_code=422,
            detail="status must be approved, rejected or reupload_required",
        )

    if status in ("rejected", "reupload_required") and not remarks:
        raise HTTPException(
            status_code=422,
            detail="Remarks are required for rejection or re-upload request",
        )

    if status == "approved" and not document.file_url:
        raise HTTPException(
            status_code=400,
            detail="Document has not been uploaded",
        )

    old_status = document.status

    document.status = {
        "approved": "VERIFIED",
        "rejected": "REJECTED",
        "reupload_required": "REUPLOAD_REQUIRED",
    }[status]

    document.rejection_reason = (
        remarks if status in ("rejected", "reupload_required") else None
    )

    document.verified_by = current_user.id
    document.verified_at = datetime.now(timezone.utc)

    application_auto_approved = False

    try:
        db.flush()

        # Update original StudentApplication status/counters.
        student_application = db.query(StudentApplication).filter(
            StudentApplication.id == document.application_id,
            StudentApplication.tenant_id == document.tenant_id,
        ).first()

        if student_application:

            if (
                status in ("rejected", "reupload_required")
                and student_application.status in ("under_review", "submitted")
            ):
                student_application.status = "docs_pending"

            total = db.query(SmApplicationDocument).filter(
                SmApplicationDocument.tenant_id == document.tenant_id,
                SmApplicationDocument.application_id == student_application.id,
            ).count()

            uploaded = db.query(SmApplicationDocument).filter(
                SmApplicationDocument.tenant_id == document.tenant_id,
                SmApplicationDocument.application_id == student_application.id,
                SmApplicationDocument.file_url.isnot(None),
                SmApplicationDocument.status.notin_(
                    ["REJECTED", "REUPLOAD_REQUIRED"]
                ),
            ).count()

            student_application.docs_total = total
            student_application.docs_uploaded = uploaded

        # AUTO UPDATE COLLEGE APPLICATION STATUS.
        if status == "approved":
            application_auto_approved = (
                auto_update_college_application_status(
                    db=db,
                    application=application,
                    performed_by=current_user.id,
                )
            )

        db.commit()
        db.refresh(document)
        db.refresh(application)

    except Exception:
        db.rollback()
        raise

    response = serialize_document(document, application)

    # Additional response information.
    response["college_application_review_status"] = application.review_status
    response["college_application_auto_approved"] = application_auto_approved

    return response


@router.get("/applications/documents/{document_id}/history")
def get_document_verification_history(document_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    document, application = get_document_and_application_or_404(db, document_id, current_user)
    return {
        "document_id": document.id,
        "message": "Verification history is not stored in the Student Management document table.",
        "history": [],
        "current_document": serialize_document(document, application),
    }
