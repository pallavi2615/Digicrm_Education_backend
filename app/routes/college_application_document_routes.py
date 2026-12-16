
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    UploadFile,
    File,
    Form,
)
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.core.deps import get_current_user

from app.models.user import User
from app.models.college import College, CollegeUser
from app.models.college_application import CollegeApplication

from app.models.college_application_document import (
    CollegeApplicationDocument,
    CollegeApplicationDocumentActivity,
)

from app.schemas.college_application_document import (
    CollegeApplicationDocumentCreate,
    CollegeApplicationDocumentVerify,
    CollegeApplicationDocumentOut,
    CollegeApplicationDocumentActivityOut,
)


router = APIRouter(
    prefix="/college",
    tags=["College Document & Eligibility Verification"],
)


# ============================================================
# CONFIGURATION
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[2]

UPLOAD_ROOT = (
    PROJECT_ROOT
    / "uploads"
)

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB

ALLOWED_EXTENSIONS = {
    ".pdf",
    ".jpg",
    ".jpeg",
    ".png",
}


# ============================================================
# FILE VALIDATION
# ============================================================

def validate_file(file: UploadFile, content: bytes):

    original_filename = file.filename or ""

    extension = Path(original_filename).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Only PDF, JPG, JPEG and PNG files are allowed",
        )

    if not content:
        raise HTTPException(
            status_code=400,
            detail="Uploaded file is empty",
        )

    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="Maximum file size allowed is 10 MB",
        )

    # Validate actual file signature
    if extension == ".pdf":
        valid = content.startswith(b"%PDF-")

    elif extension in (".jpg", ".jpeg"):
        valid = content.startswith(b"\xff\xd8\xff")

    elif extension == ".png":
        valid = content.startswith(b"\x89PNG\r\n\x1a\n")

    else:
        valid = False

    if not valid:
        raise HTTPException(
            status_code=400,
            detail="File content does not match its extension",
        )

    return extension


# ============================================================
# COLLEGE ACCESS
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
            raise HTTPException(
                403,
                "Tenant not found",
            )

        college = db.query(College).filter(
            College.id == college_id,
            College.tenant_id == user.tenant_id,
        ).first()

    if not college:
        raise HTTPException(
            404,
            "College not found",
        )

    if user.role in ("super_admin", "admin"):
        return college

    assignment = db.query(CollegeUser).filter(
        CollegeUser.college_id == college.id,
        CollegeUser.tenant_id == college.tenant_id,
        CollegeUser.user_id == user.id,
    ).first()

    if not assignment:
        raise HTTPException(
            404,
            "College not found",
        )

    return college


def get_college_application_or_404(
    db: Session,
    college_application_id: int,
    user: User,
):

    query = db.query(CollegeApplication).filter(
        CollegeApplication.id == college_application_id
    )

    if user.role != "super_admin":

        if not user.tenant_id:
            raise HTTPException(
                403,
                "Tenant not found",
            )

        query = query.filter(
            CollegeApplication.tenant_id == user.tenant_id
        )

    record = query.first()

    if not record:
        raise HTTPException(
            404,
            "College application not found",
        )

    get_college_or_404(
        db,
        record.college_id,
        user,
    )

    return record


def get_document_or_404(
    db: Session,
    document_id: int,
    user: User,
):

    query = db.query(CollegeApplicationDocument).filter(
        CollegeApplicationDocument.id == document_id
    )

    if user.role != "super_admin":

        if not user.tenant_id:
            raise HTTPException(
                403,
                "Tenant not found",
            )

        query = query.filter(
            CollegeApplicationDocument.tenant_id == user.tenant_id
        )

    document = query.first()

    if not document:
        raise HTTPException(
            404,
            "Application document not found",
        )

    get_college_application_or_404(
        db,
        document.college_application_id,
        user,
    )

    return document


# ============================================================
# DOCUMENT ACTIVITY
# ============================================================

def add_document_activity(
    db: Session,
    document: CollegeApplicationDocument,
    action: str,
    user_id: int,
    old_status=None,
    new_status=None,
    remarks=None,
):

    activity = CollegeApplicationDocumentActivity(
        tenant_id=document.tenant_id,
        document_id=document.id,
        action=action,
        old_status=old_status,
        new_status=new_status,
        remarks=remarks,
        performed_by=user_id,
    )

    db.add(activity)


# ============================================================
# 1. UPLOAD ACTUAL DOCUMENT FILE
# ============================================================

@router.post(
    "/applications/{college_application_id}/documents/upload",
    response_model=CollegeApplicationDocumentOut,
    status_code=201,
)
async def upload_application_document(
    college_application_id: int,
    document_type: str = Form(...),
    document_number: str = Form(None),
    remarks: str = Form(None),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):

    if not document_type or len(document_type.strip()) < 2:
        raise HTTPException(422, "Document type must contain at least 2 characters")

    if len(document_type.strip()) > 100:
        raise HTTPException(422, "Document type cannot exceed 100 characters")

    application = get_college_application_or_404(
        db,
        college_application_id,
        current_user,
    )

    content = await file.read(MAX_FILE_SIZE + 1)

    extension = validate_file(file, content)

    # UUID filename, original filename is never used
    filename = f"{uuid4()}{extension}"

    upload_directory = UPLOAD_ROOT / "college_documents"
    upload_directory.mkdir(parents=True, exist_ok=True)

    file_path = upload_directory / filename

    document_url = "/uploads/college_documents/" + filename

    try:
        with open(file_path, "wb") as uploaded_file:
            uploaded_file.write(content)

        document = CollegeApplicationDocument(
            tenant_id=application.tenant_id,
            college_application_id=application.id,
            document_type=document_type.strip(),
            document_name=filename,
            document_url=document_url,
            document_number=document_number.strip() if document_number else None,
            status="pending",
            remarks=remarks.strip() if remarks else None,
            uploaded_by=current_user.id,
        )

        db.add(document)
        db.flush()

        add_document_activity(
            db,
            document,
            action="document_submitted",
            user_id=current_user.id,
            new_status="pending",
            remarks=remarks or "Document uploaded for verification",
        )

        db.commit()
        db.refresh(document)

        return document

    except Exception:
        db.rollback()
        if file_path.exists():
            file_path.unlink()
        raise HTTPException(status_code=500, detail="Document upload failed")

    finally:
        await file.close()

# ============================================================
# 6. RE-UPLOAD REJECTED / CORRECTION REQUIRED DOCUMENT
# POST /college/applications/documents/{document_id}/reupload
# ============================================================

@router.post(
    "/applications/documents/{document_id}/reupload",
    response_model=CollegeApplicationDocumentOut,
)
async def reupload_application_document(
    document_id: int,
    file: UploadFile = File(...),
    remarks: str = Form(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    document = get_document_or_404(
        db,
        document_id,
        current_user,
    )

    # Only rejected or re-upload-required documents can be re-uploaded.
    if document.status not in ("rejected", "reupload_required"):
        raise HTTPException(
            400,
            "Only rejected or re-upload-required documents can be re-uploaded",
        )

    content = await file.read(MAX_FILE_SIZE + 1)

    extension = validate_file(file, content)

    filename = f"{uuid4()}{extension}"

    upload_directory = UPLOAD_ROOT / "college_documents"
    upload_directory.mkdir(parents=True, exist_ok=True)

    new_file_path = upload_directory / filename

    new_document_url = "/uploads/college_documents/" + filename

    old_document_url = document.document_url

    try:
        # Save new uploaded file.
        with open(new_file_path, "wb") as uploaded_file:
            uploaded_file.write(content)

        old_status = document.status

        # Update existing document record.
        document.document_name = filename
        document.document_url = new_document_url
        document.status = "pending"

        document.remarks = (
            remarks.strip()
            if remarks and remarks.strip()
            else "Document re-uploaded for verification"
        )

        # Reset previous verification information.
        document.verified_by = None
        document.verified_at = None

        document.uploaded_by = current_user.id

        add_document_activity(
            db=db,
            document=document,
            action="document_reuploaded",
            user_id=current_user.id,
            old_status=old_status,
            new_status="pending",
            remarks=document.remarks,
        )

        db.commit()
        db.refresh(document)

        # Delete old physical file only after successful DB commit.
        if old_document_url:
            old_file_path = (
                PROJECT_ROOT
                / old_document_url.lstrip("/")
            )

            if (
                old_file_path.exists()
                and old_file_path != new_file_path
            ):
                old_file_path.unlink()

        return document

    except Exception:
        db.rollback()

        if new_file_path.exists():
            new_file_path.unlink()

        raise HTTPException(
            status_code=500,
            detail="Document re-upload failed",
        )

    finally:
        await file.close()

# ============================================================
# 2. SUBMIT DOCUMENT RECORD (OLD JSON API)
# ============================================================

@router.post(
    "/applications/documents",
    response_model=CollegeApplicationDocumentOut,
    status_code=201,
)
def create_application_document(
    payload: CollegeApplicationDocumentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):

    application = get_college_application_or_404(
        db,
        payload.college_application_id,
        current_user,
    )

    document = CollegeApplicationDocument(
        tenant_id=application.tenant_id,
        college_application_id=application.id,
        document_type=payload.document_type.strip(),
        document_name=payload.document_name.strip(),
        document_url=payload.document_url.strip(),
        document_number=payload.document_number,
        status="pending",
        uploaded_by=current_user.id,
    )

    db.add(document)
    db.flush()

    add_document_activity(
        db,
        document,
        action="document_submitted",
        user_id=current_user.id,
        new_status="pending",
        remarks="Document submitted for verification",
    )

    db.commit()
    db.refresh(document)

    return document


# ============================================================
# 3. LIST APPLICATION DOCUMENTS
# ============================================================

@router.get(
    "/applications/{college_application_id}/documents",
    response_model=list[CollegeApplicationDocumentOut],
)
def list_application_documents(
    college_application_id: int,
    status: str = Query(default=None),
    document_type: str = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):

    application = get_college_application_or_404(
        db,
        college_application_id,
        current_user,
    )

    query = db.query(CollegeApplicationDocument).filter(
        CollegeApplicationDocument.tenant_id == application.tenant_id,
        CollegeApplicationDocument.college_application_id == application.id,
    )

    if status:
        query = query.filter(
            CollegeApplicationDocument.status == status
        )

    if document_type:
        query = query.filter(
            CollegeApplicationDocument.document_type == document_type
        )

    return (
        query
        .order_by(CollegeApplicationDocument.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


# ============================================================
# 4. GET DOCUMENT DETAILS
# ============================================================

@router.get(
    "/applications/documents/{document_id}",
    response_model=CollegeApplicationDocumentOut,
)
def get_application_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):

    return get_document_or_404(
        db,
        document_id,
        current_user,
    )


# ============================================================
# 5. VERIFY / REJECT / REQUEST RE-UPLOAD
# ============================================================

@router.patch(
    "/applications/documents/{document_id}/verify",
    response_model=CollegeApplicationDocumentOut,
)
def verify_application_document(
    document_id: int,
    payload: CollegeApplicationDocumentVerify,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):

    document = get_document_or_404(
        db,
        document_id,
        current_user,
    )

    if document.status == "approved":
        raise HTTPException(
            400,
            "Approved document cannot be verified again",
        )

    if document.status == "rejected":
        raise HTTPException(
            400,
            "Rejected document cannot be verified again",
        )

    if payload.status in ("rejected", "reupload_required"):

        if not payload.remarks or not payload.remarks.strip():
            raise HTTPException(
                422,
                "Remarks are required for rejection or re-upload request",
            )

    old_status = document.status

    document.status = payload.status
    document.remarks = payload.remarks
    document.verified_by = current_user.id
    document.verified_at = datetime.now(timezone.utc)

    add_document_activity(
        db,
        document,
        action=(
            "document_approved"
            if payload.status == "approved"
            else "document_rejected"
            if payload.status == "rejected"
            else "document_reupload_requested"
        ),
        user_id=current_user.id,
        old_status=old_status,
        new_status=payload.status,
        remarks=payload.remarks,
    )

    db.commit()
    db.refresh(document)

    return document


# ============================================================
# 6. DOCUMENT VERIFICATION HISTORY
# ============================================================

@router.get(
    "/applications/documents/{document_id}/history",
    response_model=list[CollegeApplicationDocumentActivityOut],
)
def get_document_verification_history(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):

    document = get_document_or_404(
        db,
        document_id,
        current_user,
    )

    return (
        db.query(CollegeApplicationDocumentActivity)
        .filter(
            CollegeApplicationDocumentActivity.tenant_id
            == document.tenant_id,
            CollegeApplicationDocumentActivity.document_id
            == document.id,
        )
        .order_by(
            CollegeApplicationDocumentActivity.created_at.desc()
        )
        .all()
    )
