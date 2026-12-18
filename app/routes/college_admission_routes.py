
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.db.database import get_db
from app.core.deps import get_current_user

from app.models.user import User
from app.models.college import College, CollegeUser
from app.models.college_application import CollegeApplication
from app.models.student_mgmt_ext import SmApplicationDocument
from app.models.college_admission import (
    CollegeAdmission,
    CollegeAdmissionActivity,
)

from app.schemas.college_admission import (
    CollegeAdmissionCreate,
    CollegeAdmissionUpdate,
    CollegeAdmissionStatusUpdate,
    CollegeAdmissionOut,
    CollegeAdmissionActivityOut,
)


router = APIRouter(
    prefix="/college",
    tags=["College Admission Management"],
)


# ============================================================
# COMMON HELPERS
# ============================================================

def get_college_or_404(
    db: Session,
    college_id: int,
    user: User,
):
    """
    Same college access pattern as college_application_routes.py.
    """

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
            raise HTTPException(403, "Tenant not found")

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


def get_admission_or_404(
    db: Session,
    admission_id: int,
    user: User,
):
    query = db.query(CollegeAdmission).filter(
        CollegeAdmission.id == admission_id
    )

    if user.role != "super_admin":
        if not user.tenant_id:
            raise HTTPException(403, "Tenant not found")

        query = query.filter(
            CollegeAdmission.tenant_id == user.tenant_id
        )

    admission = query.first()

    if not admission:
        raise HTTPException(
            404,
            "Admission not found",
        )

    get_college_or_404(
        db,
        admission.college_id,
        user,
    )

    return admission


def add_admission_activity(
    db: Session,
    admission: CollegeAdmission,
    action: str,
    user_id: int,
    old_status=None,
    new_status=None,
    remarks=None,
):
    activity = CollegeAdmissionActivity(
        tenant_id=admission.tenant_id,
        admission_id=admission.id,
        action=action,
        old_status=old_status,
        new_status=new_status,
        remarks=remarks,
        performed_by=user_id,
    )

    db.add(activity)


# ============================================================
# 1. CREATE ADMISSION
# POST /college/admissions
# ============================================================

@router.post(
    "/admissions",
    response_model=CollegeAdmissionOut,
)
def create_admission(
    payload: CollegeAdmissionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    college_application = get_college_application_or_404(
        db,
        payload.college_application_id,
        current_user,
    )

    # Only approved applications can be converted into admissions.
    if college_application.review_status != "approved":
        raise HTTPException(
            400,
            "Only approved applications can be admitted",
        )

    # Prevent duplicate admission for the same application.
    existing = db.query(CollegeAdmission).filter(
        CollegeAdmission.tenant_id == college_application.tenant_id,
        CollegeAdmission.college_application_id == college_application.id,
    ).first()

    if existing:
        raise HTTPException(
            400,
            "Admission already exists for this application",
        )

    admission = CollegeAdmission(
        tenant_id=college_application.tenant_id,
        college_id=college_application.college_id,
        college_application_id=college_application.id,
        admission_number="TEMP",
        admission_status="provisional",
        joining_date=payload.joining_date,
        remarks=payload.remarks,
        created_by=current_user.id,
    )

    try:
        db.add(admission)
        db.flush()

        admission.admission_number = (
            f"ADM-{datetime.now(timezone.utc).year}-"
            f"{admission.tenant_id}-"
            f"{admission.id:06d}"
        )

        add_admission_activity(
            db=db,
            admission=admission,
            action="admission_created",
            user_id=current_user.id,
            old_status=None,
            new_status="provisional",
            remarks=payload.remarks,
        )

        db.commit()
        db.refresh(admission)

        return admission

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409,
            "Admission already exists for this application",
        )

    except Exception:
        db.rollback()
        raise


# ============================================================
# 2. GET ADMISSION LIST
# GET /college/admissions
# ============================================================

@router.get(
    "/admissions",
    response_model=list[CollegeAdmissionOut],
)
def get_admissions(
    college_id: int | None = Query(default=None, gt=0),
    admission_status: str | None = Query(default=None),
    search: str | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(CollegeAdmission)

    # Tenant isolation
    if current_user.role != "super_admin":
        if not current_user.tenant_id:
            raise HTTPException(403, "Tenant not found")

        query = query.filter(
            CollegeAdmission.tenant_id == current_user.tenant_id
        )

    # College filter and access validation
    if college_id is not None:
        get_college_or_404(
            db,
            college_id,
            current_user,
        )

        query = query.filter(
            CollegeAdmission.college_id == college_id
        )

    elif current_user.role not in ("super_admin", "admin"):
        assigned_ids = db.query(
            CollegeUser.college_id
        ).filter(
            CollegeUser.user_id == current_user.id,
            CollegeUser.tenant_id == current_user.tenant_id,
        )

        query = query.filter(
            CollegeAdmission.college_id.in_(assigned_ids)
        )

    # Admission status filter
    if admission_status:
        allowed_statuses = [
            "provisional",
            "confirmed",
            "cancelled",
        ]

        if admission_status not in allowed_statuses:
            raise HTTPException(
                400,
                "Invalid admission status",
            )

        query = query.filter(
            CollegeAdmission.admission_status == admission_status
        )

    # Search by admission number
    if search:
        query = query.filter(
            CollegeAdmission.admission_number.ilike(
                f"%{search.strip()}%"
            )
        )

    return query.order_by(
        CollegeAdmission.id.desc()
    ).offset(skip).limit(limit).all()


# ============================================================
# 3. ADMISSION STATISTICS
# GET /college/admissions/stats
# ============================================================

@router.get("/admissions/stats")
def get_admission_stats(
    college_id: int | None = Query(default=None, gt=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(CollegeAdmission)

    # Tenant isolation
    if current_user.role != "super_admin":
        if not current_user.tenant_id:
            raise HTTPException(403, "Tenant not found")

        query = query.filter(
            CollegeAdmission.tenant_id == current_user.tenant_id
        )

    # College access
    if college_id is not None:
        get_college_or_404(
            db,
            college_id,
            current_user,
        )

        query = query.filter(
            CollegeAdmission.college_id == college_id
        )

    elif current_user.role not in ("super_admin", "admin"):
        assigned_ids = db.query(
            CollegeUser.college_id
        ).filter(
            CollegeUser.user_id == current_user.id,
            CollegeUser.tenant_id == current_user.tenant_id,
        )

        query = query.filter(
            CollegeAdmission.college_id.in_(assigned_ids)
        )

    total = query.count()

    provisional = query.filter(
        CollegeAdmission.admission_status == "provisional"
    ).count()

    confirmed = query.filter(
        CollegeAdmission.admission_status == "confirmed"
    ).count()

    cancelled = query.filter(
        CollegeAdmission.admission_status == "cancelled"
    ).count()

    return {
        "total_admissions": total,
        "provisional": provisional,
        "confirmed": confirmed,
        "cancelled": cancelled,
    }


# ============================================================
# 4. ELIGIBLE APPLICATIONS
# GET /college/admissions/eligible-applications
#
# IMPORTANT:
# This static route must be declared before dynamic
# admission_id routes.
# ============================================================

@router.get("/admissions/eligible-applications")
def get_eligible_applications(
    college_id: int | None = Query(default=None, gt=0),
    search: str | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(CollegeApplication).filter(
        CollegeApplication.review_status == "approved"
    )

    # Tenant isolation
    if current_user.role != "super_admin":
        if not current_user.tenant_id:
            raise HTTPException(403, "Tenant not found")

        query = query.filter(
            CollegeApplication.tenant_id == current_user.tenant_id
        )

    # College access
    if college_id is not None:
        get_college_or_404(
            db,
            college_id,
            current_user,
        )

        query = query.filter(
            CollegeApplication.college_id == college_id
        )

    elif current_user.role not in ("super_admin", "admin"):
        assigned_ids = db.query(
            CollegeUser.college_id
        ).filter(
            CollegeUser.user_id == current_user.id,
            CollegeUser.tenant_id == current_user.tenant_id,
        )

        query = query.filter(
            CollegeApplication.college_id.in_(assigned_ids)
        )

    # Exclude applications that already have admissions
    query = query.filter(
        ~db.query(CollegeAdmission.id).filter(
            CollegeAdmission.tenant_id == CollegeApplication.tenant_id,
            CollegeAdmission.college_application_id == CollegeApplication.id,
        ).exists()
    )

    # Search by application ID
    if search:
        search_value = search.strip()

        if search_value.isdigit():
            query = query.filter(
                CollegeApplication.id == int(search_value)
            )

    total = query.count()

    applications = query.order_by(
        CollegeApplication.id.desc()
    ).offset(skip).limit(limit).all()

    return {
        "total": total,
        "skip": skip,
        "limit": limit,
        "applications": [
            {
                "college_application_id": item.id,
                "tenant_id": item.tenant_id,
                "college_id": item.college_id,
                "application_id": item.application_id,
                "program_id": item.program_id,
                "campus_id": item.campus_id,
                "academic_session_id": item.academic_session_id,
                "source": item.source,
                "review_status": item.review_status,
            }
            for item in applications
        ],
    }


# ============================================================
# 5. GET ADMISSION DETAIL
# GET /college/admissions/{admission_id}
# ============================================================

@router.get(
    "/admissions/{admission_id:int}",
    response_model=CollegeAdmissionOut,
)
def get_admission_detail(
    admission_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    admission = get_admission_or_404(
        db,
        admission_id,
        current_user,
    )

    return admission


# ============================================================
# 6. UPDATE ADMISSION
# PATCH /college/admissions/{admission_id}
# ============================================================

@router.patch(
    "/admissions/{admission_id:int}",
    response_model=CollegeAdmissionOut,
)
def update_admission(
    admission_id: int,
    payload: CollegeAdmissionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    admission = get_admission_or_404(
        db,
        admission_id,
        current_user,
    )

    if admission.admission_status != "provisional":
        raise HTTPException(
            400,
            "Only provisional admissions can be updated",
        )

    update_data = payload.model_dump(
        exclude_unset=True
    )

    for field, value in update_data.items():
        setattr(admission, field, value)

    admission.updated_by = current_user.id

    add_admission_activity(
        db=db,
        admission=admission,
        action="admission_updated",
        user_id=current_user.id,
        old_status=admission.admission_status,
        new_status=admission.admission_status,
        remarks=payload.remarks,
    )

    db.commit()
    db.refresh(admission)

    return admission


# ============================================================
# 7. CONFIRM / CANCEL ADMISSION
# PATCH /college/admissions/{admission_id}/status
# ============================================================


@router.patch(
    "/admissions/{admission_id:int}/status",
    response_model=CollegeAdmissionOut,
)
def update_admission_status(
    admission_id: int,
    payload: CollegeAdmissionStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    admission = get_admission_or_404(
        db,
        admission_id,
        current_user,
    )

    old_status = admission.admission_status
    new_status = payload.admission_status

    # Allowed status transitions
    allowed_transitions = {
        "provisional": ["confirmed", "cancelled"],
        "confirmed": ["cancelled"],
        "cancelled": [],
    }

    if new_status not in allowed_transitions.get(old_status, []):
        raise HTTPException(
            status_code=400,
            detail=(
                f"Cannot change admission status "
                f"from {old_status} to {new_status}"
            ),
        )

    # Cancellation reason is mandatory.
    if new_status == "cancelled":
        if not payload.remarks or not payload.remarks.strip():
            raise HTTPException(
                status_code=400,
                detail="Cancellation reason is required",
            )

        admission.cancellation_reason = payload.remarks.strip()

    # Documents must be uploaded and verified before confirmation.
    if new_status == "confirmed":

        # Get linked college application.
        college_application = db.query(
            CollegeApplication
        ).filter(
            CollegeApplication.id == admission.college_application_id,
            CollegeApplication.tenant_id == admission.tenant_id,
        ).first()

        if not college_application:
            raise HTTPException(
                status_code=404,
                detail="College application not found",
            )

        # Fetch original student-uploaded documents.
        documents = db.query(
            SmApplicationDocument
        ).filter(
            SmApplicationDocument.tenant_id == admission.tenant_id,
            SmApplicationDocument.application_id
            == college_application.application_id,
            SmApplicationDocument.file_url.isnot(None),
        ).all()

        # At least one uploaded document must exist.
        if not documents:
            raise HTTPException(
                status_code=400,
                detail="Cannot confirm admission. No documents uploaded",
            )

        # Every uploaded document must be verified.
        unverified_documents = [
            document
            for document in documents
            if (document.status or "").upper() != "VERIFIED"
        ]

        if unverified_documents:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Cannot confirm admission. "
                    "All uploaded documents must be verified"
                ),
            )

        admission.confirmed_by = current_user.id
        admission.confirmed_at = datetime.now(timezone.utc)

    admission.admission_status = new_status
    admission.updated_by = current_user.id

    add_admission_activity(
        db=db,
        admission=admission,
        action=f"admission_{new_status}",
        user_id=current_user.id,
        old_status=old_status,
        new_status=new_status,
        remarks=payload.remarks,
    )

    try:
        db.commit()
        db.refresh(admission)

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Admission status update conflict",
        )

    except Exception:
        db.rollback()
        raise

    return admission



# ============================================================
# 8. ADMISSION HISTORY
# GET /college/admissions/{admission_id}/history
# ============================================================

@router.get(
    "/admissions/{admission_id:int}/history",
    response_model=list[CollegeAdmissionActivityOut],
)
def get_admission_history(
    admission_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    admission = get_admission_or_404(
        db,
        admission_id,
        current_user,
    )

    history = db.query(
        CollegeAdmissionActivity
    ).filter(
        CollegeAdmissionActivity.tenant_id == admission.tenant_id,
        CollegeAdmissionActivity.admission_id == admission.id,
    ).order_by(
        CollegeAdmissionActivity.id.desc()
    ).all()

    return history
