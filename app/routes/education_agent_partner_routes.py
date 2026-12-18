from datetime import datetime, timezone
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.db.database import get_db
from app.core.deps import get_current_user
from app.core.security import hash_password
from app.models.user import User
from app.models.college import College, CollegeUser
from app.models.education_agent_partner import (
    EducationPartner, EducationAgent, EducationPartnerCollege, EducationAgentCollege,
)
from app.schemas.education_agent_partner import (
    PartnerCreate, PartnerUpdate, PartnerOut, AgentCreate, AgentUpdate,
    AgentOut, LinkCollege, AssignAgentPartner,
)

router = APIRouter(prefix="/education/agent-partners", tags=["Agent & Partner Management"])
ADMIN_ROLES = {"super_admin", "admin"}
MANAGEMENT_ROLES = ADMIN_ROLES | {"college_portal"}


def _tenant(user: User) -> int:
    if user.role == "super_admin" and user.tenant_id:
        return user.tenant_id
    if not user.tenant_id:
        raise HTTPException(403, "Tenant not found for current user")
    return user.tenant_id


def _manager(user: User):
    if user.role not in MANAGEMENT_ROLES:
        raise HTTPException(403, "Only admin or college portal can manage agents and partners")


def _partner(db: Session, tenant_id: int, partner_id: int) -> EducationPartner:
    row = db.query(EducationPartner).filter(
        EducationPartner.id == partner_id,
        EducationPartner.tenant_id == tenant_id,
    ).first()
    if not row:
        raise HTTPException(404, "Partner not found")
    return row


def _agent(db: Session, tenant_id: int, agent_id: int):
    row = db.query(EducationAgent).filter(
        EducationAgent.id == agent_id,
        EducationAgent.tenant_id == tenant_id,
    ).first()
    if not row:
        raise HTTPException(404, "Agent not found")
    return row


def _college(db: Session, tenant_id: int, college_id: int, user: User):
    q = db.query(College).filter(College.id == college_id, College.tenant_id == tenant_id)
    college = q.first()
    if not college:
        raise HTTPException(404, "College not found in this tenant")
    if user.role == "college_portal":
        assigned = db.query(CollegeUser.id).filter(
            CollegeUser.tenant_id == tenant_id,
            CollegeUser.college_id == college_id,
            CollegeUser.user_id == user.id,
        ).first()
        if not assigned:
            raise HTTPException(403, "You are not assigned to this college")
    return college


def _agent_out(db: Session, row: EducationAgent):
    u = db.query(User).filter(User.id == row.user_id).first()
    return AgentOut(
        id=row.id, tenant_id=row.tenant_id, user_id=row.user_id,
        partner_id=row.partner_id, agent_code=row.agent_code,
        agent_type=row.agent_type, full_name=u.full_name if u else "",
        email=u.email if u else "", phone=u.phone if u else None,
        commission_type=row.commission_type, commission_value=row.commission_value,
        status=row.status, city=row.city, state=row.state, created_at=row.created_at,
    )


# -------------------- PARTNERS --------------------
@router.post("/partners", response_model=PartnerOut, status_code=status.HTTP_201_CREATED)
def create_partner(payload: PartnerCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _manager(user)
    tid = _tenant(user)
    if payload.contract_start and payload.contract_end and payload.contract_end < payload.contract_start:
        raise HTTPException(400, "contract_end cannot be earlier than contract_start")
    row = EducationPartner(tenant_id=tid, **payload.model_dump(), created_by=user.id)
    db.add(row)
    try:
        db.commit()
        db.refresh(row)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Partner code already exists in this tenant")
    return row


@router.get("/partners", response_model=List[PartnerOut])
def list_partners(status_filter: Optional[str] = Query(None, alias="status"), partner_type: Optional[str] = None,
                  db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _manager(user)
    q = db.query(EducationPartner).filter(EducationPartner.tenant_id == _tenant(user))
    if status_filter:
        q = q.filter(EducationPartner.status == status_filter)
    if partner_type:
        q = q.filter(EducationPartner.partner_type == partner_type)
    return q.order_by(EducationPartner.created_at.desc()).all()


@router.get("/partners/{partner_id}", response_model=PartnerOut)
def get_partner(partner_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _manager(user)
    return _partner(db, _tenant(user), partner_id)


@router.patch("/partners/{partner_id}", response_model=PartnerOut)
def update_partner(partner_id: int, payload: PartnerUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _manager(user)
    row = _partner(db, _tenant(user), partner_id)
    data = payload.model_dump(exclude_unset=True)
    start = data.get("contract_start", row.contract_start)
    end = data.get("contract_end", row.contract_end)
    if start and end and end < start:
        raise HTTPException(400, "contract_end cannot be earlier than contract_start")
    for key, value in data.items():
        setattr(row, key, value)
    if data.get("status") == "active":
        row.approved_by = user.id
        row.approved_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return row


# -------------------- AGENTS --------------------
@router.post("/agents", response_model=AgentOut, status_code=status.HTTP_201_CREATED)
def create_agent(payload: AgentCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _manager(user)
    tid = _tenant(user)
    email = str(payload.email).strip().lower()
    if db.query(User.id).filter(User.email.ilike(email)).first():
        raise HTTPException(409, "Email already registered")
    partner = _partner(db, tid, payload.partner_id) if payload.partner_id else None
    if partner and partner.status != "active":
        raise HTTPException(400, "Agent can only be linked to an active partner")
    user_row = User(
        full_name=payload.full_name.strip(), email=email,
        password_hash=hash_password(payload.password), role=payload.agent_type,
        status="active", phone=payload.phone, tenant_id=tid,
        invited_by=user.id,
    )
    db.add(user_row)
    try:
        db.flush()
        agent = EducationAgent(
            tenant_id=tid, user_id=user_row.id, partner_id=payload.partner_id,
            agent_code=payload.agent_code, agent_type=payload.agent_type,
            commission_type=payload.commission_type, commission_value=payload.commission_value,
            address=payload.address, city=payload.city, state=payload.state,
            notes=payload.notes, created_by=user.id,
        )
        db.add(agent)
        db.commit()
        db.refresh(agent)
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Agent code or user already exists in this tenant")
    return _agent_out(db, agent)


@router.get("/agents", response_model=List[AgentOut])
def list_agents(partner_id: Optional[int] = Query(None), status_filter: Optional[str] = Query(None, alias="status"),
                db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _manager(user)
    q = db.query(EducationAgent).filter(EducationAgent.tenant_id == _tenant(user))
    if partner_id is not None:
        q = q.filter(EducationAgent.partner_id == partner_id)
    if status_filter:
        q = q.filter(EducationAgent.status == status_filter)
    return [_agent_out(db, a) for a in q.order_by(EducationAgent.created_at.desc()).all()]


@router.get("/agents/{agent_id}", response_model=AgentOut)
def get_agent(agent_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _manager(user)
    return _agent_out(db, _agent(db, _tenant(user), agent_id))


@router.patch("/agents/{agent_id}", response_model=AgentOut)
def update_agent(agent_id: int, payload: AgentUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _manager(user)
    tid = _tenant(user)
    row = _agent(db, tid, agent_id)
    data = payload.model_dump(exclude_unset=True)
    if "partner_id" in data and data["partner_id"] is not None:
        partner = _partner(db, tid, data["partner_id"])
        if partner.status != "active":
            raise HTTPException(400, "Agent can only be linked to an active partner")
    for key, value in data.items():
        setattr(row, key, value)
    user_row = db.query(User).filter(User.id == row.user_id).first()
    if user_row and "status" in data:
        user_row.status = "active" if data["status"] == "active" else "inactive"
    db.commit()
    db.refresh(row)
    return _agent_out(db, row)


@router.patch("/agents/{agent_id}/partner", response_model=AgentOut)
def assign_agent_partner(agent_id: int, payload: AssignAgentPartner, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _manager(user)
    tid = _tenant(user)
    row = _agent(db, tid, agent_id)
    if payload.partner_id:
        partner = _partner(db, tid, payload.partner_id)
        if partner.status != "active":
            raise HTTPException(400, "Partner must be active")
    row.partner_id = payload.partner_id
    db.commit()
    db.refresh(row)
    return _agent_out(db, row)


# -------------------- PARTNER / AGENT COLLEGE ACCESS --------------------
@router.post("/partners/{partner_id}/colleges", status_code=201)
def link_partner_college(partner_id: int, payload: LinkCollege, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _manager(user)
    tid = _tenant(user)
    partner = _partner(db, tid, partner_id)
    _college(db, tid, payload.college_id, user)
    existing = db.query(EducationPartnerCollege).filter_by(tenant_id=tid, partner_id=partner.id, college_id=payload.college_id).first()
    if existing:
        existing.status = "active"
        db.commit()
        return {"message": "Partner-college link already existed and is active", "id": existing.id}
    row = EducationPartnerCollege(tenant_id=tid, partner_id=partner.id, college_id=payload.college_id, created_by=user.id)
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"message": "Partner linked with college successfully", "id": row.id}


@router.get("/partners/{partner_id}/colleges")
def list_partner_colleges(partner_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _manager(user)
    tid = _tenant(user)
    _partner(db, tid, partner_id)
    rows = db.query(EducationPartnerCollege, College).join(College, College.id == EducationPartnerCollege.college_id).filter(
        EducationPartnerCollege.tenant_id == tid, EducationPartnerCollege.partner_id == partner_id,
    ).all()
    return [{"id": link.id, "college_id": c.id, "college_name": c.institution_name, "status": link.status} for link, c in rows]


@router.post("/agents/{agent_id}/colleges", status_code=201)
def link_agent_college(agent_id: int, payload: LinkCollege, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _manager(user)
    tid = _tenant(user)
    agent = _agent(db, tid, agent_id)
    _college(db, tid, payload.college_id, user)
    if agent.partner_id:
        partner_link = db.query(EducationPartnerCollege.id).filter_by(
            tenant_id=tid, partner_id=agent.partner_id, college_id=payload.college_id, status="active"
        ).first()
        if not partner_link:
            raise HTTPException(400, "First link the agent's partner with this college")
    existing = db.query(EducationAgentCollege).filter_by(tenant_id=tid, agent_id=agent_id, college_id=payload.college_id).first()
    if existing:
        existing.status = "active"
        db.commit()
        return {"message": "Agent-college link already existed and is active", "id": existing.id}
    row = EducationAgentCollege(tenant_id=tid, agent_id=agent_id, college_id=payload.college_id, created_by=user.id)
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"message": "Agent linked with college successfully", "id": row.id}


@router.get("/agents/{agent_id}/colleges")
def list_agent_colleges(agent_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _manager(user)
    tid = _tenant(user)
    _agent(db, tid, agent_id)
    rows = db.query(EducationAgentCollege, College).join(College, College.id == EducationAgentCollege.college_id).filter(
        EducationAgentCollege.tenant_id == tid, EducationAgentCollege.agent_id == agent_id,
    ).all()
    return [{"id": link.id, "college_id": c.id, "college_name": c.institution_name, "status": link.status} for link, c in rows]


@router.get("/dashboard")
def agent_partner_dashboard(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _manager(user)
    tid = _tenant(user)
    return {
        "partners": {
            "total": db.query(EducationPartner).filter_by(tenant_id=tid).count(),
            "active": db.query(EducationPartner).filter_by(tenant_id=tid, status="active").count(),
            "pending": db.query(EducationPartner).filter_by(tenant_id=tid, status="pending").count(),
        },
        "agents": {
            "total": db.query(EducationAgent).filter_by(tenant_id=tid).count(),
            "active": db.query(EducationAgent).filter_by(tenant_id=tid, status="active").count(),
            "inactive": db.query(EducationAgent).filter(EducationAgent.tenant_id == tid, EducationAgent.status != "active").count(),
        },
        "partner_college_links": db.query(EducationPartnerCollege).filter_by(tenant_id=tid, status="active").count(),
        "agent_college_links": db.query(EducationAgentCollege).filter_by(tenant_id=tid, status="active").count(),
    }
