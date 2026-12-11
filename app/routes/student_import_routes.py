
import csv
import io
import secrets
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.db.database import get_db
from app.core.deps import get_current_user
from app.core.security import hash_password
from app.models.user import User
from app.models.student import StudentProfile

router = APIRouter(
    prefix="/student-import",
    tags=["Student CSV Import"]
)

def clean_value(value):
    if value is None:
        return None

    value = str(value).strip()

    if not value or value.lower() in ("nan", "none", "null"):
        return None

    if value.endswith(".0") and value[:-2].isdigit():
        value = value[:-2]

    return value

def import_student_row(db, tenant_id, row):

    name = clean_value(row.get("Name"))
    email = clean_value(row.get("Email"))
    mobile = clean_value(row.get("Mobile"))

    if not name:
        raise ValueError("Student name is required")

    if not email or "@" not in email:
        raise ValueError("Valid email is required")

    email = email.lower()

    import_record = {
        "name": name,
        "mobile": mobile,
        "email": email,
        "city": clean_value(row.get("City")),
        "state": clean_value(row.get("State")),
        "course": clean_value(row.get("Course")),
        "branch": clean_value(row.get("Branch")),
        "exam": clean_value(row.get("Exam")),
        "rank": clean_value(row.get("Rank")),
        "budget": clean_value(row.get("Budget")),
        "delivery_mode": clean_value(row.get("Delivery mode")),
        "hostel_required": clean_value(row.get("Hostel required")),
        "colleges": clean_value(row.get("Colleges")),
        "message": clean_value(row.get("Message")),
        "source_created_at": clean_value(row.get("Created")),
        "source": "CSV_IMPORT"
    }

    student_user = (
        db.query(User)
        .filter(func.lower(User.email) == email)
        .first()
    )

    if student_user:

        if student_user.tenant_id != tenant_id:
            raise ValueError(
                "Email belongs to another tenant"
            )

        if student_user.role != "student":
            raise ValueError(
                "Email already belongs to a non-student account"
            )

        student_profile = (
            db.query(StudentProfile)
            .filter(
                StudentProfile.user_id == student_user.id,
                StudentProfile.tenant_id == tenant_id
            )
            .first()
        )

        if not student_profile:
            student_profile = StudentProfile(
                tenant_id=tenant_id,
                user_id=student_user.id,
                student_number=(
                    f"STU-{tenant_id}-"
                    f"{uuid.uuid4().hex[:8].upper()}"
                ),
                student_status="active",
                academic_info={}
            )

            db.add(student_profile)
            db.flush()

        result = "updated"

    else:

        temporary_password = secrets.token_urlsafe(24)

        student_user = User(
            full_name=name,
            email=email,
            phone=mobile,
            password_hash=hash_password(temporary_password),
            role="student",
            status="active",
            tenant_id=tenant_id,
            is_onboarded=False,
            email_verified=False,
            must_change_password=True
        )

        db.add(student_user)
        db.flush()

        student_profile = StudentProfile(
            tenant_id=tenant_id,
            user_id=student_user.id,
            student_number=(
                f"STU-{tenant_id}-"
                f"{uuid.uuid4().hex[:8].upper()}"
            ),
            city=import_record["city"],
            state=import_record["state"],
            interested_course=import_record["course"],
            student_status="active",
            academic_info={}
        )

        db.add(student_profile)
        db.flush()

        result = "created"

    # Preserve all previous CSV enquiry records
    academic_info = dict(
        student_profile.academic_info or {}
    )

    import_records = academic_info.get(
        "csv_import_records", []
    )

    import_records.append({
        **import_record,
        "imported_at": datetime.now(
            timezone.utc
        ).isoformat()
    })

    academic_info["csv_import_records"] = import_records
    academic_info["latest_csv_import"] = import_record

    student_profile.academic_info = academic_info

    if import_record["city"] not in (None, "Not provided"):
        student_profile.city = import_record["city"]

    if import_record["state"] not in (None, "Not provided"):
        student_profile.state = import_record["state"]

    if import_record["course"]:
        student_profile.interested_course = import_record["course"]

    return result

@router.post("/students/csv")
async def import_students_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):

    tenant_id = getattr(current_user, "tenant_id", None)

    if not tenant_id:
        raise HTTPException(
            status_code=400,
            detail="Tenant ID not found"
        )

    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(
            status_code=400,
            detail="Only CSV files are allowed"
        )

    content = await file.read()

    if not content:
        raise HTTPException(
            status_code=400,
            detail="CSV file is empty"
        )

    try:
        decoded = content.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(decoded))

        if not reader.fieldnames:
            raise HTTPException(
                status_code=400,
                detail="CSV headers missing"
            )

        reader.fieldnames = [
            field.strip() for field in reader.fieldnames
        ]

        required_columns = [
            "Name", "Mobile", "Email", "City", "State",
            "Course", "Branch", "Exam", "Rank", "Budget",
            "Delivery mode", "Hostel required", "Colleges",
            "Message", "Created"
        ]

        missing = [
            col for col in required_columns
            if col not in reader.fieldnames
        ]

        if missing:
            raise HTTPException(
                status_code=400,
                detail={
                    "message": "Missing CSV columns",
                    "columns": missing
                }
            )

        rows = list(reader)

    except UnicodeDecodeError:
        raise HTTPException(
            status_code=400,
            detail="Please upload UTF-8 CSV"
        )

    created = 0
    updated = 0
    skipped = 0
    errors = []

    for row_number, row in enumerate(rows, start=2):

        try:
            with db.begin_nested():

                result = import_student_row(
                    db=db,
                    tenant_id=tenant_id,
                    row=row
                )

                if result == "created":
                    created += 1
                else:
                    updated += 1

        except Exception as exc:
            skipped += 1

            errors.append({
                "row": row_number,
                "email": clean_value(row.get("Email")),
                "error": str(exc)
            })

    try:
        db.commit()

    except Exception:
        db.rollback()

        raise HTTPException(
            status_code=500,
            detail="Unable to save imported students"
        )

    return {
        "success": True,
        "message": "CSV import completed",
        "total_rows": len(rows),
        "students_created": created,
        "existing_students_updated": updated,
        "skipped": skipped,
        "errors": errors
    }