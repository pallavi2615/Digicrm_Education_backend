# from fastapi import APIRouter, Depends, Query
# from sqlalchemy.orm import Session
# from sqlalchemy import func, desc, extract
# from datetime import date, datetime, timedelta
# from typing import Optional

# from app.db.database import get_db
# from app.core.deps import get_current_user
# from app.core.permissions import require_feature_permission  # <-- NEW
# from app.models.user import User
# from app.models.lead import Lead
# from app.models.proposal import Proposal
# from app.models.audit_log import AuditLog
# from app.models.task import Task
# from dateutil.relativedelta import relativedelta 

# router = APIRouter(prefix="/dashboard", tags=["Dashboard"])

# SUPER_ADMIN_ROLE = "super_admin"


# def _apply_tenant_filter(query, model, user: User):
#     """Apply role-based tenant filtering. SuperAdmin → no filter."""
#     if user.role != SUPER_ADMIN_ROLE:
#         query = query.filter(model.tenant_id == user.tenant_id)

#     if user.role in ("sales_executive", "executive"):
#         # Check karo model mein `assigned_to` hai ya nahi
#         if hasattr(model, "assigned_to"):
#             query = query.filter(model.assigned_to == user.id)
#     return query


# # ============================================================
# # STATS — 10 Cards
# # ============================================================

# @router.get("/stats")
# def get_dashboard_stats(
#     # 🔒 FEATURE MATRIX: dashboard.view
#     user: User = Depends(require_feature_permission("dashboard", "view")),
#     db: Session = Depends(get_db),
# ):
#     """Retrieve dashboard statistics."""

#     # === LEADS ===
#     leads_query = _apply_tenant_filter(db.query(Lead), Lead, user)
#     total_leads = leads_query.count()
#     qualified = leads_query.filter(Lead.status == "qualified").count()
#     won_leads = leads_query.filter(Lead.status == "won").count()
#     lost_leads = leads_query.filter(Lead.status == "lost").count()

#     open_deals = leads_query.filter(
#         ~Lead.status.in_(["won", "lost"])
#     ).count()

#     # === PROPOSALS ===
#     proposals_query = _apply_tenant_filter(db.query(Proposal), Proposal, user)

#     # === Revenue ===
#     revenue = (
#         _apply_tenant_filter(
#             db.query(func.coalesce(func.sum(Lead.estimated_value), 0)),
#             Lead,
#             user,
#         )
#         .filter(Lead.status == "won")
#         .scalar()
#         or 0
#     )

#     # === Pipeline value ===
#     OPEN_STAGES = {"new", "contacted", "qualified", "proposal_sent", "negotiation"}

#     pipeline_value = (
#         leads_query
#         .filter(Lead.status.in_(list(OPEN_STAGES)))
#         .with_entities(func.coalesce(func.sum(Lead.estimated_value), 0))
#         .scalar()
#         or 0
#     )

#     # === Average deal size ===
#     total_proposals = proposals_query.count()
#     total_proposal_value = (
#         proposals_query
#         .with_entities(func.sum(Proposal.amount))
#         .scalar()
#         or 0
#     )
#     avg_deal_size = (
#         float(total_proposal_value) / total_proposals
#         if total_proposals > 0
#         else 0
#     )

#     # === Conversion ===
#     conversion_rate = (
#         (won_leads / total_leads * 100)
#         if total_leads > 0
#         else 0
#     )

#     # === Tasks today ===
#     tasks_query = _apply_tenant_filter(
#         db.query(func.count(Task.id)), Task, user
#     )
#     tasks_today = (
#         tasks_query
#         .filter(func.date(Task.due_date) == date.today())
#         .filter(Task.status != "completed")
#         .scalar()
#         or 0
#     )

#     return {
#         "total_leads": total_leads,
#         "qualified": qualified,
#         "open_deals": open_deals,
#         "won": won_leads,
#         "lost": lost_leads,
#         "revenue": float(revenue),
#         "pipeline_value": float(pipeline_value),
#         "avg_deal_size": float(avg_deal_size),
#         "conversion_rate": round(conversion_rate, 2),
#         "tasks_today": tasks_today,
#     }


# # ============================================================
# # REVENUE CHART (Monthly)
# # ============================================================

# # @router.get("/revenue-chart")
# # def get_revenue_chart(
# #     months: int = Query(12, ge=1, le=24),
# #     # 🔒 FEATURE MATRIX: dashboard.view
# #     user: User = Depends(require_feature_permission("dashboard", "view")),
# #     db: Session = Depends(get_db),
# # ):
# #     query = _apply_tenant_filter(db.query(Proposal), Proposal, user)
# #     query = query.filter(Proposal.status == "accepted")

# #     now = datetime.utcnow()
# #     start_date = now - timedelta(days=months * 30)

# #     results = (
# #         query
# #         .filter(Proposal.accepted_at >= start_date)
# #         .with_entities(
# #             extract("year", Proposal.accepted_at).label("year"),
# #             extract("month", Proposal.accepted_at).label("month"),
# #             func.sum(Proposal.amount).label("revenue"),
# #             func.count(Proposal.id).label("count"),
# #         )
# #         .group_by("year", "month")
# #         .order_by("year", "month")
# #         .all()
# #     )

# #     month_names = [
# #         "Jan", "Feb", "Mar", "Apr", "May", "Jun",
# #         "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"
# #     ]

# #     data = []
# #     for row in results:
# #         month_idx = int(row.month) - 1
# #         data.append({
# #             "month": month_names[month_idx],
# #             "year": int(row.year),
# #             "label": f"{month_names[month_idx]} {int(row.year)}",
# #             "revenue": float(row.revenue or 0),
# #             "count": int(row.count or 0),
# #         })

# #     return {"data": data}

# @router.get("/revenue-chart")
# def get_revenue_chart(
#     months: int = Query(12, ge=1, le=24),
#     user: User = Depends(require_feature_permission("dashboard", "view")),
#     db: Session = Depends(get_db),
# ):
#     query = _apply_tenant_filter(db.query(Proposal), Proposal, user)
#     query = query.filter(Proposal.status == "accepted")

#     # ─────────────────────────────────────────
#     # 12 months ka range: current month + 11 pichhle
#     # ─────────────────────────────────────────
#     now = datetime.utcnow()
#     end_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
#     start_month = end_month - relativedelta(months=months - 1)

#     results = (
#         query
#         .filter(Proposal.accepted_at >= start_month)
#         .with_entities(
#             extract("year", Proposal.accepted_at).label("year"),
#             extract("month", Proposal.accepted_at).label("month"),
#             func.sum(Proposal.amount).label("revenue"),
#             func.count(Proposal.id).label("count"),
#         )
#         .group_by("year", "month")
#         .order_by("year", "month")
#         .all()
#     )

#     # ─────────────────────────────────────────
#     # DB results ko dict mein convert karo
#     # Key: "2025-11", "2025-12", ...
#     # ─────────────────────────────────────────
#     data_map = {}
#     for row in results:
#         key = f"{int(row.year)}-{int(row.month):02d}"
#         data_map[key] = {
#             "revenue": float(row.revenue or 0),
#             "count": int(row.count or 0),
#         }

#     month_names = [
#         "Jan", "Feb", "Mar", "Apr", "May", "Jun",
#         "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"
#     ]

#     # ─────────────────────────────────────────
#     # 12 months ka COMPLETE skeleton banao
#     # Missing months → revenue: 0
#     # ─────────────────────────────────────────
#     data = []
#     current = start_month
#     for _ in range(months):
#         key = f"{current.year}-{current.month:02d}"
#         month_idx = current.month - 1

#         entry = data_map.get(key, {"revenue": 0.0, "count": 0})

#         data.append({
#             "month": month_names[month_idx],
#             "year": current.year,
#             "label": f"{month_names[month_idx]} {current.year}",
#             "revenue": entry["revenue"],
#             "count": entry["count"],
#         })

#         current = current + relativedelta(months=1)

#     return {"data": data}

# # ============================================================
# # LEAD SOURCES
# # ============================================================

# @router.get("/lead-sources")
# def get_lead_sources(
#     # 🔒 FEATURE MATRIX: dashboard.view
#     user: User = Depends(require_feature_permission("dashboard", "view")),
#     db: Session = Depends(get_db),
# ):
#     query = _apply_tenant_filter(db.query(Lead), Lead, user)

#     results = (
#         query
#         .with_entities(
#             Lead.source,
#             func.count(Lead.id).label("count"),
#         )
#         .group_by(Lead.source)
#         .order_by(desc("count"))
#         .all()
#     )

#     total = sum(int(row.count or 0) for row in results)

#     data = []
#     for row in results:
#         count = int(row.count or 0)
#         data.append({
#             "source": row.source or "unknown",
#             "count": count,
#             "percentage": round((count / total * 100) if total > 0 else 0, 2),
#         })

#     return {"data": data, "total": total}


# # ============================================================
# # RECENT ACTIVITY
# # ============================================================

# @router.get("/recent-activity")
# def get_recent_activity(
#     limit: int = Query(20, ge=1, le=100),
#     # 🔒 FEATURE MATRIX: dashboard.view
#     user: User = Depends(require_feature_permission("dashboard", "view")),
#     db: Session = Depends(get_db),
# ):
#     """Return recent activity across audit logs, leads, and proposals."""
#     activities = []

#     # === AUDIT LOGS ===
#     audit_query = _apply_tenant_filter(
#         db.query(AuditLog), AuditLog, user
#     )
#     audit_logs = audit_query.order_by(
#         desc(AuditLog.created_at)
#     ).limit(limit).all()

#     for log in audit_logs:
#         log_user = db.query(User).filter(User.id == log.user_id).first()
#         user_name = log_user.full_name if log_user else "System"

#         activities.append({
#             "type": "audit",
#             "action": log.action,
#             "entity": log.table_name,       
#             "entity_id": str(log.row_id) if log.row_id else None,
#             "title": f"{log.action}",
#             "description": f"by {user_name}",
#             "created_at": log.created_at.isoformat() if log.created_at else None,
#         })

#     # === LEADS ===
#     leads_query = _apply_tenant_filter(db.query(Lead), Lead, user)
#     recent_leads = leads_query.order_by(desc(Lead.created_at)).limit(limit).all()

#     for lead in recent_leads:
#         activities.append({
#             "type": "lead_created",
#             "action": "Created lead",
#             "title": f"Created lead: {lead.name or lead.email or 'Unknown'}",
#             "description": f"Source: {lead.source} • Status: {lead.status}",
#             "entity_id": lead.id,
#             "created_at": lead.created_at.isoformat() if lead.created_at else None,
#         })

#     # === PROPOSALS ===
#     proposals_query = _apply_tenant_filter(db.query(Proposal), Proposal, user)
#     recent_proposals = proposals_query.order_by(
#         desc(Proposal.created_at)
#     ).limit(limit).all()

#     for proposal in recent_proposals:
#         activities.append({
#             "type": "proposal_created",
#             "action": "Updated proposals",
#             "title": f"Proposal: {proposal.title}",
#             "description": f"₹{proposal.amount} • Status: {proposal.status}",
#             "entity_id": proposal.id,
#             "created_at": proposal.created_at.isoformat() if proposal.created_at else None,
#         })

#     activities.sort(
#         key=lambda x: x["created_at"] or "",
#         reverse=True,
#     )

#     return {"data": activities[:limit]}


# # ============================================================
# # PIPELINE
# # ============================================================

# @router.get("/pipeline")
# def get_pipeline(
#     # 🔒 FEATURE MATRIX: dashboard.view
#     user: User = Depends(require_feature_permission("dashboard", "view")),
#     db: Session = Depends(get_db),
# ):
#     query = _apply_tenant_filter(db.query(Proposal), Proposal, user)

#     results = (
#         query
#         .with_entities(
#             Proposal.pipeline_stage,
#             func.count(Proposal.id).label("count"),
#             func.sum(Proposal.amount).label("value"),
#         )
#         .group_by(Proposal.pipeline_stage)
#         .all()
#     )

#     data = []
#     for row in results:
#         data.append({
#             "stage": row.pipeline_stage or "unknown",
#             "count": int(row.count or 0),
#             "value": float(row.value or 0),
#         })

#     return {"data": data}


# # ============================================================
# # FUNNEL
# # ============================================================

# @router.get("/funnel")
# def get_sales_funnel(
#     # 🔒 FEATURE MATRIX: dashboard.view
#     user: User = Depends(require_feature_permission("dashboard", "view")),
#     db: Session = Depends(get_db),
# ):
#     """Return complete sales funnel with lead and proposal counts."""

#     leads_query = _apply_tenant_filter(db.query(Lead), Lead, user)

#     new_count = leads_query.filter(Lead.status == "new").count()
#     contacted_count = leads_query.filter(Lead.status == "contacted").count()
#     qualified_count = leads_query.filter(Lead.status == "qualified").count()
#     won_count = leads_query.filter(Lead.status == "won").count()
#     lost_count = leads_query.filter(Lead.status == "lost").count()

#     proposals_query = _apply_tenant_filter(db.query(Proposal), Proposal, user)

#     proposal_sent = proposals_query.filter(Proposal.status == "sent").count()
#     negotiation = proposals_query.filter(
#         Proposal.pipeline_stage == "negotiation"
#     ).count()

#     total_leads = new_count + contacted_count + qualified_count + won_count + lost_count

#     return {
#         "stages": [
#             {"name": "new", "label": "New", "count": new_count},
#             {"name": "contacted", "label": "Contacted", "count": contacted_count},
#             {"name": "qualified", "label": "Qualified", "count": qualified_count},
#             {"name": "proposal_sent", "label": "Proposal Sent", "count": proposal_sent},
#             {"name": "negotiation", "label": "Negotiation", "count": negotiation},
#             {"name": "won", "label": "Won", "count": won_count},
#         ],
#         "total_leads": total_leads,
#         "conversion_rate": (
#             round(won_count / total_leads * 100, 2)
#             if total_leads > 0
#             else 0
#         ),
#     }


# # ============================================================
# # TOP PERFORMERS
# # ============================================================

# @router.get("/top-performers")
# def get_top_performers(
#     limit: int = Query(5, ge=1, le=20),
#     # 🔒 FEATURE MATRIX: dashboard.view
#     user: User = Depends(require_feature_permission("dashboard", "view")),
#     db: Session = Depends(get_db),
# ):
#     """Return top owners by revenue and top lead sources."""

#     proposals_query = _apply_tenant_filter(db.query(Proposal), Proposal, user)

#     top_owners = (
#         proposals_query
#         .filter(Proposal.status == "accepted")
#         .with_entities(
#             Proposal.owner,
#             func.sum(Proposal.amount).label("revenue"),
#             func.count(Proposal.id).label("deals"),
#         )
#         .group_by(Proposal.owner)
#         .order_by(desc("revenue"))
#         .limit(limit)
#         .all()
#     )

#     leads_query = _apply_tenant_filter(db.query(Lead), Lead, user)

#     top_sources = (
#         leads_query
#         .with_entities(
#             Lead.source,
#             func.count(Lead.id).label("count"),
#         )
#         .group_by(Lead.source)
#         .order_by(desc("count"))
#         .limit(limit)
#         .all()
#     )

#     return {
#         "top_owners": [
#             {
#                 "owner": row.owner or "Unassigned",
#                 "revenue": float(row.revenue or 0),
#                 "deals": int(row.deals or 0),
#             }
#             for row in top_owners
#         ],
#         "top_sources": [
#             {
#                 "source": row.source or "unknown",
#                 "count": int(row.count or 0),
#             }
#             for row in top_sources
#         ],
#     }



from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import func, desc, extract
from datetime import date, datetime, timedelta
from typing import Optional

from app.db.database import get_db
from app.core.deps import get_current_user
from app.core.permissions import require_feature_permission
from app.core.constants import (
    SUPER_ADMIN_ROLE as SA_CONST,
    ADMIN_ROLE,
    MANAGER_ROLE,
    EXECUTIVE_ROLE,
)
from app.core.scoping import scope_leads, scope_query
from app.models.user import User
from app.models.lead import Lead
from app.models.proposal import Proposal
from app.models.audit_log import AuditLog
from app.models.fintech import Commission, Lender, LoanApplication, LoanStage
from app.routes.fintech_common_routes import scope_loans
from sqlalchemy import func
from app.models.task import Task
from app.models.tenant import Tenant
from app.models.education import EduBatch, EduBranch, EduCourse
from app.models.it_project import ITProject
from app.models.it_ticket import ITTicket
from dateutil.relativedelta import relativedelta

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])

SUPER_ADMIN_ROLE = "super_admin"


# ════════════════════════════════════════════════════════════
# ROLE-BASED SCOPE HELPERS (per model)
# ════════════════════════════════════════════════════════════

def _scope_leads(query, user, db):
    return scope_leads(query, user, db)


def _scope_proposals(query, user, db):
    return scope_query(query, user, db, owner_field="created_by")


def _scope_tasks(query, user, db):
    return scope_query(query, user, db, owner_field="assigned_to")


def _scope_audit(query, user, db):
    """Audit log scoping — super_admin all, admin tenant, mgr/exec own actions."""
    if user.role == SA_CONST:
        return query
    if not user.tenant_id:
        return query.filter(AuditLog.id == -1)  # nothing

    if user.role == ADMIN_ROLE:
        return query.filter(AuditLog.tenant_id == user.tenant_id)

    # Manager / Executive → only their own actions
    return query.filter(
        AuditLog.tenant_id == user.tenant_id,
        AuditLog.user_id == user.id,
    )


# ════════════════════════════════════════════════════════════
# INDUSTRY RESOLVER (for industry-specific endpoints)
# ════════════════════════════════════════════════════════════

# Maps industry name (lowercased) → normalized slug
INDUSTRY_SLUG_MAP = {
    "it company": "it",
    "it": "it",
    "information technology": "it",
    "real estate": "realestate",
    "realestate": "realestate",
    "property": "realestate",
    "fintech dsa": "fintech",
    "fintech": "fintech",
    "education": "education",
    "coaching": "coaching",
    "healthcare": "healthcare",
    "healthcare clinics": "healthcare",
    "insurance": "insurance",
    "automotive": "automotive",
    "travel": "travel",
    "manufacturing": "manufacturing",
    "product sales": "productsales",
    "creator": "creator",
    "creator crm": "creator",
    "distribution": "distribution",
    "distribution os": "distribution",
    "restaurant": "restaurant",
    "restaurant os": "restaurant",
}


def _normalize_industry_key(value: Optional[str]) -> Optional[str]:
    name = (value or "").strip().lower()
    key = "".join(character for character in name if character.isalnum())
    aliases = {
        "fintechdsa": "fintech",
        "financialservices": "fintech",
        "financialservicesfintech": "fintech",
        "highereducation": "education",
        "edtech": "education",
        "edutech": "education",
        "coaching": "education",
        "itservices": "it",
    }
    return aliases.get(key) or INDUSTRY_SLUG_MAP.get(name) or key or None


def _tenant_industry_key(tenant: Tenant) -> Optional[str]:
    return _normalize_industry_key(tenant.industry or tenant.industry_template)


def _resolve_industry_key(user: User, db: Session, requested: Optional[str] = None) -> Optional[str]:
    if user.role == SA_CONST:
        return _normalize_industry_key(requested)
    tenant = db.get(Tenant, user.tenant_id) if user.tenant_id else None
    return _tenant_industry_key(tenant) if tenant else None


@router.get("/workspace")
def get_dashboard_workspace(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tenant = db.get(Tenant, user.tenant_id) if user.tenant_id else None
    if tenant is None:
        if user.role != SA_CONST or user.tenant_id:
            raise HTTPException(404, "Workspace not found")
        return {"tenant_id": None, "industry": "platform", "launched": True}
    return {
        "tenant_id": tenant.id,
        "industry": _tenant_industry_key(tenant),
        "launched": bool(tenant.is_onboarded),
    }


@router.get("/industry/education")
def get_education_industry_dashboard(
    days: int = Query(30, ge=1, le=365),
    user: User = Depends(require_feature_permission("dashboard", "view")),
    db: Session = Depends(get_db),
):
    tenant = db.get(Tenant, user.tenant_id) if user.tenant_id else None
    if tenant is None or not tenant.is_onboarded or _tenant_industry_key(tenant) != "education":
        raise HTTPException(403, "A launched Education workspace is required")

    cutoff = datetime.utcnow() - timedelta(days=days)
    # CRM enquiries are leads. Programme and batch figures describe the current setup.
    enquiries = _scope_leads(db.query(Lead), user, db).filter(
        Lead.tenant_id == tenant.id, Lead.created_at >= cutoff,
    )
    pipeline = (
        enquiries.with_entities(Lead.status, func.count(Lead.id))
        .group_by(Lead.status).order_by(Lead.status).all()
    )
    active_batches = db.query(EduBatch).filter(
        EduBatch.tenant_id == tenant.id, EduBatch.is_active.is_(True),
    )
    return {
        "enquiries": sum(count for _, count in pipeline),
        "active_courses": db.query(EduCourse).filter(
            EduCourse.tenant_id == tenant.id, EduCourse.is_active.is_(True),
        ).count(),
        "active_branches": db.query(EduBranch).filter(
            EduBranch.tenant_id == tenant.id, EduBranch.is_active.is_(True),
        ).count(),
        "active_batches": active_batches.count(),
        "pipeline": [{"stage": stage or "unspecified", "count": count} for stage, count in pipeline],
    }


# ════════════════════════════════════════════════════════════
# STATS — 10 Cards
# ════════════════════════════════════════════════════════════
def _dashboard_loans(query, user, loan_type):
    query = scope_loans(query.filter(LoanApplication.tenant_id == user.tenant_id), user)
    if loan_type and loan_type != "all":
        from app.services.loan_products import ALIASES, normalize_loan_type

        key = normalize_loan_type(loan_type)
        names = ALIASES.get(key, (loan_type.strip().lower(),))
        query = query.filter(func.lower(func.replace(LoanApplication.loan_type, "_", " ")).in_(names))
    return query


def _disbursements(query, user, loan_type, cutoff):
    return _dashboard_loans(query, user, loan_type).filter(
        LoanApplication.stage == LoanStage.DISBURSED,
        LoanApplication.disbursed_amount > 0,
        LoanApplication.disbursed_at >= cutoff,
        LoanApplication.disbursed_at <= datetime.utcnow(),
    )


@router.get("/stats")
def get_dashboard_stats(
    metric: Optional[str] = Query(None),
    days: int = Query(30, ge=1, le=365),
    loan_type: Optional[str] = Query(None),
    user: User = Depends(require_feature_permission("dashboard", "view")),
    db: Session = Depends(get_db),
):
    # === LEADS ===
    leads_query = _scope_leads(db.query(Lead), user, db)
    total_leads = leads_query.count()
    qualified = leads_query.filter(Lead.status == "qualified").count()
    won_leads = leads_query.filter(Lead.status == "won").count()
    lost_leads = leads_query.filter(Lead.status == "lost").count()
    open_deals = leads_query.filter(~Lead.status.in_(["won", "lost"])).count()

    # === PROPOSALS ===
    proposals_query = _scope_proposals(db.query(Proposal), user, db)

    # === Revenue ===
    revenue = (
        _scope_leads(db.query(func.coalesce(func.sum(Lead.estimated_value), 0)), user, db)
        .filter(Lead.status == "won")
        .scalar()
        or 0
    )

    # === Pipeline value ===
    OPEN_STAGES = {"new", "contacted", "qualified", "proposal_sent", "negotiation"}
    pipeline_value = (
        leads_query
        .filter(Lead.status.in_(list(OPEN_STAGES)))
        .with_entities(func.coalesce(func.sum(Lead.estimated_value), 0))
        .scalar()
        or 0
    )

    # === Average deal size ===
    total_proposals = proposals_query.count()
    total_proposal_value = (
        proposals_query.with_entities(func.sum(Proposal.amount)).scalar() or 0
    )
    avg_deal_size = (
        float(total_proposal_value) / total_proposals if total_proposals > 0 else 0
    )

    # === Conversion ===
    conversion_rate = (won_leads / total_leads * 100) if total_leads > 0 else 0

    # === Tasks today ===
    tasks_query = _scope_tasks(db.query(func.count(Task.id)), user, db)
    tasks_today = (
        tasks_query
        .filter(func.date(Task.due_date) == date.today())
        .filter(Task.status != "completed")
        .scalar()
        or 0
    )

    loan_metrics = {}
    if metric == "loans":
        cutoff = datetime.utcnow() - timedelta(days=days)
        loans = _dashboard_loans(db.query(LoanApplication), user, loan_type)
        applications = loans.filter(LoanApplication.created_at >= cutoff)
        disbursed = _disbursements(db.query(LoanApplication), user, loan_type, cutoff)
        received = db.query(func.coalesce(func.sum(Commission.received_amount), 0)).join(
            LoanApplication, LoanApplication.id == Commission.loan_id,
        ).filter(Commission.tenant_id == user.tenant_id,
                 Commission.received_date >= cutoff, Commission.received_date <= datetime.utcnow(),
                 LoanApplication.stage == LoanStage.DISBURSED)
        loan_metrics = {
            "applications": applications.count(),
            "approved": applications.filter(LoanApplication.stage.in_(
                [LoanStage.SANCTIONED, LoanStage.DISBURSED],
            )).count(),
            "disbursed": float(disbursed.with_entities(func.coalesce(func.sum(LoanApplication.disbursed_amount), 0)).scalar()),
            "commission_earned": float(_dashboard_loans(received, user, loan_type).scalar()),
        }

    return {
        "total_leads": total_leads,
        "qualified": qualified,
        "open_deals": open_deals,
        "won": won_leads,
        "lost": lost_leads,
        "revenue": float(revenue),
        "pipeline_value": float(pipeline_value),
        "avg_deal_size": float(avg_deal_size),
        "conversion_rate": round(conversion_rate, 2),
        "tasks_today": tasks_today,
        **loan_metrics,
    }


# ════════════════════════════════════════════════════════════
# REVENUE CHART (Monthly)
# ════════════════════════════════════════════════════════════
@router.get("/revenue-chart")
def get_revenue_chart(
    months: int = Query(12, ge=1, le=24),
    metric: Optional[str] = Query(None),
    days: int = Query(30, ge=1, le=365),
    loan_type: Optional[str] = Query(None),
    user: User = Depends(require_feature_permission("dashboard", "view")),
    db: Session = Depends(get_db),
):
    query = _scope_proposals(db.query(Proposal), user, db)
    query = query.filter(Proposal.status == "accepted")

    now = datetime.utcnow()
    end_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    start_month = end_month - relativedelta(months=months - 1)

    if metric == "loans":
        cutoff = now - timedelta(days=days)
        start_month = cutoff.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        months = (now.year - cutoff.year) * 12 + now.month - cutoff.month + 1
        query = _disbursements(db.query(LoanApplication), user, loan_type, cutoff)
        event_date, amount, row_id = LoanApplication.disbursed_at, LoanApplication.disbursed_amount, LoanApplication.id
    else:
        query = query.filter(Proposal.accepted_at >= start_month)
        event_date, amount, row_id = Proposal.accepted_at, Proposal.amount, Proposal.id

    results = query.with_entities(
        extract("year", event_date).label("year"),
        extract("month", event_date).label("month"),
        func.sum(amount).label("revenue"),
        func.count(row_id).label("count"),
    ).group_by("year", "month").order_by("year", "month").all()

    data_map = {}
    for row in results:
        key = f"{int(row.year)}-{int(row.month):02d}"
        data_map[key] = {"revenue": float(row.revenue or 0), "count": int(row.count or 0)}

    month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                   "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

    data = []
    current = start_month
    for _ in range(months):
        key = f"{current.year}-{current.month:02d}"
        month_idx = current.month - 1
        entry = data_map.get(key, {"revenue": 0.0, "count": 0})
        data.append({
            "month": month_names[month_idx],
            "year": current.year,
            "label": f"{month_names[month_idx]} {current.year}",
            "revenue": entry["revenue"],
            "count": entry["count"],
        })
        current = current + relativedelta(months=1)

    return {"data": data}


# ════════════════════════════════════════════════════════════
# LEAD SOURCES
# ════════════════════════════════════════════════════════════
@router.get("/lead-sources")
def get_lead_sources(
    user: User = Depends(require_feature_permission("dashboard", "view")),
    db: Session = Depends(get_db),
):
    query = _scope_leads(db.query(Lead), user, db)

    results = (
        query
        .with_entities(Lead.source, func.count(Lead.id).label("count"))
        .group_by(Lead.source)
        .order_by(desc("count"))
        .all()
    )

    total = sum(int(row.count or 0) for row in results)

    data = []
    for row in results:
        count = int(row.count or 0)
        data.append({
            "source": row.source or "unknown",
            "count": count,
            "percentage": round((count / total * 100) if total > 0 else 0, 2),
        })

    return {"data": data, "total": total}


# ════════════════════════════════════════════════════════════
# RECENT ACTIVITY
# ════════════════════════════════════════════════════════════
@router.get("/recent-activity")
def get_recent_activity(
    limit: int = Query(20, ge=1, le=100),
    user: User = Depends(require_feature_permission("dashboard", "view")),
    db: Session = Depends(get_db),
):
    activities = []

    # === AUDIT LOGS ===
    audit_query = _scope_audit(db.query(AuditLog), user, db)
    audit_logs = audit_query.order_by(desc(AuditLog.created_at)).limit(limit).all()

    for log in audit_logs:
        log_user = db.query(User).filter(User.id == log.user_id).first()
        user_name = log_user.full_name if log_user else "System"
        activities.append({
            "type": "audit",
            "action": log.action,
            "entity": log.table_name,
            "entity_id": str(log.row_id) if log.row_id else None,
            "title": f"{log.action}",
            "description": f"by {user_name}",
            "created_at": log.created_at.isoformat() if log.created_at else None,
        })

    # === LEADS ===
    leads_query = _scope_leads(db.query(Lead), user, db)
    recent_leads = leads_query.order_by(desc(Lead.created_at)).limit(limit).all()
    for lead in recent_leads:
        activities.append({
            "type": "lead_created",
            "action": "Created lead",
            "title": f"Created lead: {lead.name or lead.email or 'Unknown'}",
            "description": f"Source: {lead.source} • Status: {lead.status}",
            "entity_id": lead.id,
            "created_at": lead.created_at.isoformat() if lead.created_at else None,
        })

    # === PROPOSALS ===
    proposals_query = _scope_proposals(db.query(Proposal), user, db)
    recent_proposals = proposals_query.order_by(desc(Proposal.created_at)).limit(limit).all()
    for proposal in recent_proposals:
        activities.append({
            "type": "proposal_created",
            "action": "Updated proposals",
            "title": f"Proposal: {proposal.title}",
            "description": f"₹{proposal.amount} • Status: {proposal.status}",
            "entity_id": proposal.id,
            "created_at": proposal.created_at.isoformat() if proposal.created_at else None,
        })

    activities.sort(key=lambda x: x["created_at"] or "", reverse=True)
    return {"data": activities[:limit]}


# ════════════════════════════════════════════════════════════
# PIPELINE
# ════════════════════════════════════════════════════════════
@router.get("/pipeline")
def get_pipeline(
    user: User = Depends(require_feature_permission("dashboard", "view")),
    db: Session = Depends(get_db),
):
    query = _scope_proposals(db.query(Proposal), user, db)

    results = (
        query
        .with_entities(
            Proposal.pipeline_stage,
            func.count(Proposal.id).label("count"),
            func.sum(Proposal.amount).label("value"),
        )
        .group_by(Proposal.pipeline_stage)
        .all()
    )

    return {
        "data": [
            {
                "stage": row.pipeline_stage or "unknown",
                "count": int(row.count or 0),
                "value": float(row.value or 0),
            }
            for row in results
        ]
    }


# ════════════════════════════════════════════════════════════
# FUNNEL
# ════════════════════════════════════════════════════════════
@router.get("/funnel")
def get_sales_funnel(
    user: User = Depends(require_feature_permission("dashboard", "view")),
    db: Session = Depends(get_db),
):
    """
    Sales funnel — counts based on Lead.status.
    Matches the Pipeline page exactly.
    """
    leads_query = _scope_leads(db.query(Lead), user, db)

    new_count         = leads_query.filter(Lead.status == "new").count()
    contacted_count   = leads_query.filter(Lead.status == "contacted").count()
    qualified_count   = leads_query.filter(Lead.status == "qualified").count()
    proposal_count    = leads_query.filter(Lead.status == "proposal_sent").count()
    negotiation_count = leads_query.filter(Lead.status == "negotiation").count()
    won_count         = leads_query.filter(Lead.status == "won").count()
    lost_count        = leads_query.filter(Lead.status == "lost").count()

    total_leads = (
        new_count + contacted_count + qualified_count
        + proposal_count + negotiation_count
        + won_count + lost_count
    )

    return {
        "stages": [
            {"name": "new",           "label": "New",           "count": new_count},
            {"name": "contacted",     "label": "Contacted",     "count": contacted_count},
            {"name": "qualified",     "label": "Qualified",     "count": qualified_count},
            {"name": "proposal_sent", "label": "Proposal Sent", "count": proposal_count},
            {"name": "negotiation",   "label": "Negotiation",   "count": negotiation_count},
            {"name": "won",           "label": "Won",           "count": won_count},
            {"name": "lost",          "label": "Lost",          "count": lost_count},
        ],
        "total_leads": total_leads,
        "conversion_rate": (
            round(won_count / total_leads * 100, 2) if total_leads > 0 else 0
        ),
        "lost_rate": (
            round(lost_count / total_leads * 100, 2) if total_leads > 0 else 0
        ),
    }

# ════════════════════════════════════════════════════════════
# TOP PERFORMERS
# ════════════════════════════════════════════════════════════
@router.get("/top-performers")
def get_top_performers(
    limit: int = Query(5, ge=1, le=20),
    user: User = Depends(require_feature_permission("dashboard", "view")),
    db: Session = Depends(get_db),
):
    proposals_query = _scope_proposals(db.query(Proposal), user, db)

    top_owners = (
        proposals_query
        .filter(Proposal.status == "accepted")
        .with_entities(
            Proposal.owner,
            func.sum(Proposal.amount).label("revenue"),
            func.count(Proposal.id).label("deals"),
        )
        .group_by(Proposal.owner)
        .order_by(desc("revenue"))
        .limit(limit)
        .all()
    )

    leads_query = _scope_leads(db.query(Lead), user, db)

    top_sources = (
        leads_query
        .with_entities(Lead.source, func.count(Lead.id).label("count"))
        .group_by(Lead.source)
        .order_by(desc("count"))
        .limit(limit)
        .all()
    )

    return {
        "top_owners": [
            {
                "owner": row.owner or "Unassigned",
                "revenue": float(row.revenue or 0),
                "deals": int(row.deals or 0),
            }
            for row in top_owners
        ],
        "top_sources": [
            {"source": row.source or "unknown", "count": int(row.count or 0)}
            for row in top_sources
        ],
    }


# ════════════════════════════════════════════════════════════
# INDUSTRY-SPECIFIC DASHBOARD — IT
# ════════════════════════════════════════════════════════════
@router.get("/industry/it")
def get_it_industry_dashboard(
    user: User = Depends(require_feature_permission("dashboard", "view")),
    db: Session = Depends(get_db),
):
    """
    IT industry-specific metrics for the combined dashboard.
    Sirf tab allowed jab user ka industry 'it' ho (ya SuperAdmin ho).
    """
    # Security check
    if user.role != SA_CONST:
        industry_key = _resolve_industry_key(user, db)
        if industry_key != "it":
            raise HTTPException(403, "Access denied: not an IT industry tenant")

    # ── Scoping helpers ──
    def _scope_projects(query):
        if user.role == SA_CONST:
            return query
        if not user.tenant_id:
            return query.filter(ITProject.id == -1)
        return query.filter(ITProject.tenant_id == user.tenant_id)

    def _scope_tickets(query):
        if user.role == SA_CONST:
            return query
        if not user.tenant_id:
            return query.filter(ITTicket.id == -1)
        return query.filter(ITTicket.tenant_id == user.tenant_id)

    # ── KPI 1: Active Projects ──
    active_projects = _scope_projects(
        db.query(func.count(ITProject.id))
    ).filter(ITProject.status == "active").scalar() or 0

    # ── KPI 2: Delivered ──
    delivered = _scope_projects(
        db.query(func.count(ITProject.id))
    ).filter(ITProject.status == "delivered").scalar() or 0

    # ── KPI 3: Open Tickets ──
    open_tickets = _scope_tickets(
        db.query(func.count(ITTicket.id))
    ).filter(ITTicket.status == "open").scalar() or 0

    # ── KPI 4: Revenue Booked ──
    revenue_booked = _scope_projects(
        db.query(func.coalesce(func.sum(ITProject.amount), 0))
    ).scalar() or 0

    # ── Chart 1: Projects by Stage ──
    projects_by_stage = _scope_projects(
        db.query(
            ITProject.stage,
            func.count(ITProject.id).label("count"),
        )
    ).group_by(ITProject.stage).all()

    # ── Chart 2: Tickets by Priority ──
    tickets_by_priority = _scope_tickets(
        db.query(
            ITTicket.priority,
            func.count(ITTicket.id).label("count"),
        )
    ).group_by(ITTicket.priority).all()

    return {
        "industry": "it",
        "active_projects": int(active_projects),
        "delivered": int(delivered),
        "open_tickets": int(open_tickets),
        "revenue_booked": float(revenue_booked),
        "projects_by_stage": [
            {"stage": row.stage or "unknown", "count": int(row.count or 0)}
            for row in projects_by_stage
        ],
        "tickets_by_priority": [
            {"priority": row.priority or "medium", "count": int(row.count or 0)}
            for row in tickets_by_priority
        ],
    }


# ════════════════════════════════════════════════════════════
# INDUSTRY-SPECIFIC DASHBOARD — REAL ESTATE
# ════════════════════════════════════════════════════════════
@router.get("/industry/realestate")
def get_realestate_industry_dashboard(
    user: User = Depends(require_feature_permission("dashboard", "view")),
    db: Session = Depends(get_db),
):
    """
    Real Estate industry-specific metrics.
    Agar RE models available nahi hain toh graceful empty response.
    """
    if user.role != SA_CONST:
        industry_key = _resolve_industry_key(user, db)
        if industry_key != "realestate":
            raise HTTPException(403, "Access denied: not a Real Estate tenant")

    # Try importing RE models — graceful fallback
    try:
        from app.models.realestate import Property, SiteVisit
    except ImportError:
        return {
            "industry": "realestate",
            "properties_listed": 0,
            "site_visits_this_week": 0,
            "deals_closed": 0,
            "inventory_available": 0,
            "visits_by_status": [],
            "properties_by_type": [],
        }

    def _scope_property(query):
        if user.role == SA_CONST:
            return query
        if not user.tenant_id:
            return query.filter(Property.id == -1)
        return query.filter(Property.tenant_id == user.tenant_id)

    def _scope_visits(query):
        if user.role == SA_CONST:
            return query
        if not user.tenant_id:
            return query.filter(SiteVisit.id == -1)
        return query.filter(SiteVisit.tenant_id == user.tenant_id)

    # ── KPIs ──
    properties_listed = _scope_property(db.query(func.count(Property.id))).scalar() or 0

    inventory_available = _scope_property(
        db.query(func.count(Property.id))
    ).filter(Property.status == "available").scalar() or 0

    week_start = date.today() - timedelta(days=date.today().weekday())
    site_visits_this_week = _scope_visits(
        db.query(func.count(SiteVisit.id))
    ).filter(SiteVisit.scheduled_at >= week_start).scalar() or 0

    deals_closed = _scope_property(
        db.query(func.count(Property.id))
    ).filter(Property.status == "sold").scalar() or 0

    # ── Charts ──
    visits_by_status = _scope_visits(
        db.query(
            SiteVisit.status,
            func.count(SiteVisit.id).label("count"),
        )
    ).group_by(SiteVisit.status).all()

    properties_by_type = _scope_property(
        db.query(
            Property.property_type,
            func.count(Property.id).label("count"),
        )
    ).group_by(Property.property_type).all()

    return {
        "industry": "realestate",
        "properties_listed": int(properties_listed),
        "site_visits_this_week": int(site_visits_this_week),
        "deals_closed": int(deals_closed),
        "inventory_available": int(inventory_available),
        "visits_by_status": [
            {"status": row.status or "pending", "count": int(row.count or 0)}
            for row in visits_by_status
        ],
        "properties_by_type": [
            {"type": row.property_type or "unknown", "count": int(row.count or 0)}
            for row in properties_by_type
        ],
    }


# ════════════════════════════════════════════════════════════
# GENERIC INDUSTRY DISPATCHER (future-proof)
# ════════════════════════════════════════════════════════════
@router.get("/industry/fintech")
def get_fintech_industry_dashboard(
    days: int = Query(30, ge=1, le=365),
    loan_type: Optional[str] = Query(None),
    user: User = Depends(require_feature_permission("dashboard", "view")),
    db: Session = Depends(get_db),
):
    tenant = db.get(Tenant, user.tenant_id) if user.tenant_id else None
    if tenant is None or not tenant.is_onboarded or _tenant_industry_key(tenant) != "fintech":
        raise HTTPException(403, "A launched Fintech workspace is required")
    return get_dashboard_stats(
        metric="loans", days=days, loan_type=loan_type, user=user, db=db,
    )


@router.get("/industry/{industry_key}")
def get_industry_dashboard(
    industry_key: str,
    user: User = Depends(require_feature_permission("dashboard", "view")),
    db: Session = Depends(get_db),
):
    """
    Dynamic industry dispatcher.
    Naye industry add karne ke liye bas naya handler add karo.
    """
    key = industry_key.lower().replace(" ", "").replace("-", "").replace("_", "")

    if key == "it":
        return get_it_industry_dashboard(user=user, db=db)
    if key == "realestate":
        return get_realestate_industry_dashboard(user=user, db=db)

    # Fallback: graceful empty
    return {
        "industry": key,
        "message": "No industry dashboard configured",
    }

# ════════════════════════════════════════════════════════════
# TOP LENDERS — NEW ENDPOINT (fixes 404)
# ════════════════════════════════════════════════════════════

@router.get("/top-lenders")
def get_top_lenders(
    limit: int = Query(5, ge=1, le=20),
    days: Optional[int] = Query(30, ge=1, le=365),
    country: Optional[str] = Query(None),
    loan_type: Optional[str] = Query(None),
    user: User = Depends(require_feature_permission("dashboard", "view")),
    db: Session = Depends(get_db),
):
    """Top lenders by disbursed amount."""
    cutoff = datetime.utcnow() - timedelta(days=days or 30)
    
    q = db.query(
        Lender.id,
        Lender.name,
        func.coalesce(func.sum(LoanApplication.disbursed_amount), 0).label("disbursed"),
        func.count(LoanApplication.id).label("deal_count"),
    ).join(LoanApplication, LoanApplication.lender_id == Lender.id).filter(Lender.tenant_id == user.tenant_id)
    q = _disbursements(q, user, loan_type, cutoff)

    rows = q.group_by(Lender.id, Lender.name).order_by(func.sum(LoanApplication.disbursed_amount).desc()).limit(limit).all()
    
    total = sum(float(r.disbursed or 0) for r in rows) or 1.0
    
    return [
        {
            "id": r.id,
            "name": r.name,
            "value": float(r.disbursed or 0),
            "deals": int(r.deal_count or 0),
            "percent": round(float(r.disbursed or 0) / total * 100, 2),
        }
        for r in rows
    ]


# ════════════════════════════════════════════════════════════
# LOAN TYPES — NEW ENDPOINT (fixes 404)
# ════════════════════════════════════════════════════════════
@router.get("/loan-types")
def get_loan_types(
    days: Optional[int] = Query(30, ge=1, le=365),
    country: Optional[str] = Query(None),
    loan_type: Optional[str] = Query(None),
    user: User = Depends(require_feature_permission("dashboard", "view")),
    db: Session = Depends(get_db),
):
    """Distribution of loan types by disbursed amount."""
    cutoff = datetime.utcnow() - timedelta(days=days or 30)
    
    q = db.query(
        LoanApplication.loan_type,
        func.count(LoanApplication.id).label("count"),
        func.coalesce(func.sum(LoanApplication.disbursed_amount), 0).label("amount"),
    )
    q = _disbursements(q, user, loan_type, cutoff)
    
    rows = q.group_by(LoanApplication.loan_type).order_by(func.sum(LoanApplication.disbursed_amount).desc()).all()
    
    return [
        {
            "name": r.loan_type or "Other",
            "value": float(r.amount or 0),
            "count": int(r.count or 0),
        }
        for r in rows
    ]


# ════════════════════════════════════════════════════════════
# RECENT APPLICATIONS — NEW ENDPOINT (fixes 404)
# ════════════════════════════════════════════════════════════
@router.get("/recent-applications")
def get_recent_applications(
    limit: int = Query(5, ge=1, le=50),
    days: Optional[int] = Query(30, ge=1, le=365),
    country: Optional[str] = Query(None),
    loan_type: Optional[str] = Query(None),
    user: User = Depends(require_feature_permission("dashboard", "view")),
    db: Session = Depends(get_db),
):
    """Most recent loan applications."""
    cutoff = datetime.utcnow() - timedelta(days=days or 30)
    
    q = db.query(LoanApplication).filter(
        LoanApplication.tenant_id == user.tenant_id,
        LoanApplication.created_at >= cutoff,
    )
    
    if loan_type and loan_type != "all":
        q = q.filter(LoanApplication.loan_type == loan_type)
    
    rows = q.order_by(desc(LoanApplication.created_at)).limit(limit).all()
    
    # Lender names map
    lender_ids = [r.lender_id for r in rows if r.lender_id]
    lenders_map = {}
    if lender_ids:
        for l in db.query(Lender.id, Lender.name).filter(Lender.id.in_(lender_ids)).all():
            lenders_map[l.id] = l.name
    
    return [
        {
            "id": r.application_number or f"APP-{r.id}",
            "applicant": r.applicant_name or "—",
            "loan_type": r.loan_type or "—",
            "amount": float(r.loan_amount or 0),
            "lender": lenders_map.get(r.lender_id, "—"),
            "status": r.stage.value if r.stage else "—",
            "agent": "—",  # can join User table if needed
            "updated_at": r.updated_at.isoformat() if r.updated_at else None,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


# ════════════════════════════════════════════════════════════
# TASKS — NEW ENDPOINT (fixes 404)
# ════════════════════════════════════════════════════════════
@router.get("/tasks")
def get_dashboard_tasks(
    limit: int = Query(5, ge=1, le=50),
    days: Optional[int] = Query(30, ge=1, le=365),
    user: User = Depends(require_feature_permission("dashboard", "view")),
    db: Session = Depends(get_db),
):
    """Today's and upcoming tasks for the current user."""
    # Scope tasks to current user (or their tenant)
    q = db.query(Task).filter(
        Task.assigned_to == user.id,
        Task.status != "completed",
    )
    
    # Overdue + today + upcoming
    rows = q.order_by(Task.due_date.asc()).limit(limit).all()
    
    return [
        {
            "id": t.id,
            "title": t.title or t.description or "Task",
            "badge": t.priority if hasattr(t, "priority") else None,
            "due": t.due_date.isoformat() if t.due_date else None,
            "done": t.status == "completed",
        }
        for t in rows
    ]