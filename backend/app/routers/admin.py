"""Admin & Manager CRUD, policies, agent configuration, jobs, and audit log endpoints."""

from __future__ import annotations

import csv
import io
from datetime import date, datetime
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.auth import hash_secret, require_roles
from app.db import get_db
from app.domain.workflow import build_draft_snapshot
from app.models import (
    AgentAction,
    AgentConfig,
    Asset,
    Customer,
    DocumentRequirement,
    Job,
    JobPart,
    Part,
    Policy,
    Product,
    SystemSettings,
    Transcript,
    User,
)

router = APIRouter(prefix="/api/admin", tags=["admin"])


# --- Schemas ---

class UserCreate(BaseModel):
    name: str = Field(..., min_length=2)
    email: Optional[str] = None
    phone: Optional[str] = None
    secret: str = Field(..., min_length=4)
    role: str = Field(..., pattern="^(engineer|manager|admin)$")
    preferred_language: str = "Hinglish"
    manager_id: Optional[int] = None
    discount_limit_pct: Optional[float] = None


class UserUpdate(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    role: Optional[str] = Field(default=None, pattern="^(engineer|manager|admin)$")
    preferred_language: Optional[str] = None
    manager_id: Optional[int] = None
    active: Optional[bool] = None
    discount_limit_pct: Optional[float] = None
    new_secret: Optional[str] = Field(default=None, min_length=4)


class CustomerPayload(BaseModel):
    name: str = Field(..., min_length=2)
    phone: str = Field(..., min_length=6)
    address: str = ""
    city: str = ""
    preferred_language: str = "Hinglish"


class AssetPayload(BaseModel):
    customer_id: int
    product_id: int
    serial_number: str = Field(..., min_length=3)
    purchase_date: date
    warranty_start: date
    warranty_end: date
    amc_active: bool = False
    amc_end: Optional[date] = None


class PartPayload(BaseModel):
    part_code: str = Field(..., min_length=2)
    name: str = Field(..., min_length=2)
    aliases: list[str] = Field(default_factory=list)
    unit_price: float = Field(..., ge=0)
    stock_qty: int = Field(..., ge=0)
    reorder_level: int = Field(default=5, ge=0)
    covered_under_warranty: bool = True
    component_type: Optional[str] = "general"


class PolicyUpdate(BaseModel):
    value: Any
    description: Optional[str] = None


class DocReqPayload(BaseModel):
    job_type_key: str = Field(..., min_length=2)
    required_doc_types: list[str] = Field(default_factory=list)
    required_fields: list[str] = Field(default_factory=list)
    description: str = ""


class AgentConfigUpdate(BaseModel):
    persona_name: str = Field(..., min_length=2)
    voice_name: str = "Kore"
    languages_enabled: list[str] = Field(default_factory=list)
    system_prompt_extra: str = ""
    confidence_threshold: float = Field(default=0.75, ge=0.1, le=1.0)
    enabled_tools: list[str] = Field(default_factory=list)
    greeting_style: str = "warm_hinglish"


class SystemSettingsUpdate(BaseModel):
    company_name: str
    cost_per_job_baseline_inr: float = Field(..., ge=0)
    manual_baseline_seconds: int = Field(..., ge=30)
    voice_baseline_seconds: int = Field(..., ge=10)
    claim_rejection_baseline_pct: float = Field(..., ge=0, le=100)
    demo_mode: bool


class AdminAssignJobPayload(BaseModel):
    engineer_id: int = Field(..., ge=1)
    customer_id: int = Field(..., ge=1)
    asset_id: Optional[int] = Field(default=None, ge=1)
    issue_description: str = ""


class AdminReassignJobPayload(BaseModel):
    engineer_id: int = Field(..., ge=1)


# --- Jobs ---

@router.get("/jobs")
def admin_list_jobs(
    q: str = "",
    status_filter: Optional[str] = None,
    warranty_decision: Optional[str] = None,
    billing_type: Optional[str] = None,
    engineer_id: Optional[int] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    page: int = 1,
    page_size: int = 25,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("manager", "admin")),
) -> dict[str, Any]:
    stmt = select(Job).order_by(Job.started_at.desc(), Job.id.desc())
    if current_user.role == "manager":
        team_ids = [u.id for u in db.scalars(select(User).where(User.manager_id == current_user.id)).all()]
        if team_ids:
            stmt = stmt.where(Job.engineer_id.in_(team_ids))
    if status_filter:
        stmt = stmt.where(Job.status == status_filter)
    if warranty_decision:
        stmt = stmt.where(Job.warranty_decision == warranty_decision)
    if billing_type:
        stmt = stmt.where(Job.billing_type == billing_type)
    if engineer_id:
        stmt = stmt.where(Job.engineer_id == engineer_id)
    if date_from:
        stmt = stmt.where(Job.started_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        stmt = stmt.where(Job.started_at <= datetime.combine(date_to, datetime.max.time()))

    all_jobs = db.scalars(stmt).all()
    ql = q.strip().lower()
    if ql:
        all_jobs = [
            j
            for j in all_jobs
            if ql in j.job_number.lower()
            or ql in (j.customer.name.lower() if j.customer else "")
            or ql in (j.engineer.name.lower() if j.engineer else "")
            or ql in (j.asset.serial_number.lower() if j.asset else "")
            or ql in (j.issue_description or "").lower()
        ]

    total = len(all_jobs)
    start = max(0, (page - 1) * page_size)
    sliced = all_jobs[start : start + page_size]

    items = [
        {
            "id": j.id,
            "job_number": j.job_number,
            "engineer_id": j.engineer_id,
            "engineer_name": j.engineer.name if j.engineer else "",
            "customer_id": j.customer_id,
            "customer_name": j.customer.name if j.customer else "",
            "asset_serial": j.asset.serial_number if j.asset else "",
            "product_model": j.asset.product.model if j.asset and j.asset.product else "",
            "status": j.status,
            "issue_description": j.issue_description,
            "warranty_decision": j.warranty_decision,
            "billing_type": j.billing_type,
            "total_amount": j.total_amount,
            "discount_pct": j.discount_pct,
            "claim_ready": j.claim_ready,
            "errors_caught_count": j.errors_caught_count,
            "language_used": j.language_used,
            "started_at": j.started_at.isoformat(),
            "closed_at": j.closed_at.isoformat() if j.closed_at else None,
            "is_seeded": j.is_seeded,
        }
        for j in sliced
    ]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.post("/jobs", status_code=status.HTTP_201_CREATED)
def admin_assign_job(
    payload: AdminAssignJobPayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("manager", "admin")),
) -> dict[str, Any]:
    """Create and assign a new field job to an engineer."""
    eng = db.get(User, payload.engineer_id)
    if not eng or not eng.active or eng.role not in {"engineer", "manager", "admin"}:
        raise HTTPException(status_code=404, detail="Target active engineer not found")
    cust = db.get(Customer, payload.customer_id)
    if not cust:
        raise HTTPException(status_code=404, detail="Customer not found")

    asset_id = payload.asset_id
    if not asset_id:
        assets = db.scalars(select(Asset).where(Asset.customer_id == cust.id)).all()
        if not assets:
            raise HTTPException(status_code=400, detail="Customer has no registered assets")
        asset_id = assets[0].id
    else:
        asset = db.get(Asset, asset_id)
        if not asset or asset.customer_id != cust.id:
            raise HTTPException(status_code=400, detail="Asset does not belong to customer")

    count = db.query(Job).count() + 1
    job = Job(
        job_number=f"JOB-{date.today().strftime('%Y%m')}-{count:04d}",
        engineer_id=eng.id,
        customer_id=cust.id,
        asset_id=asset_id,
        status="draft",
        issue_description=payload.issue_description.strip(),
        language_used=eng.preferred_language,
    )
    db.add(job)
    db.flush()
    db.add(
        AgentAction(
            job_id=job.id,
            actor="manager" if current_user.role == "manager" else "system",
            action_type="admin_assign_job",
            input={"assigned_by": current_user.id, "engineer_id": eng.id, "customer_id": cust.id, "asset_id": asset_id},
            output={"job_number": job.job_number, "engineer_name": eng.name},
            status="done",
            duration_ms=3,
        )
    )
    db.commit()
    db.refresh(job)
    return {
        "id": job.id,
        "job_number": job.job_number,
        "engineer_id": eng.id,
        "engineer_name": eng.name,
        "customer_id": cust.id,
        "customer_name": cust.name,
        "asset_serial": job.asset.serial_number if job.asset else "",
        "status": job.status,
        "issue_description": job.issue_description,
    }


@router.patch("/jobs/{job_id}/assign")
def admin_reassign_job(
    job_id: int,
    payload: AdminReassignJobPayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("manager", "admin")),
) -> dict[str, Any]:
    """Reassign an open draft/proposed job to another engineer."""
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job.status not in {"draft", "proposed"}:
        raise HTTPException(status_code=400, detail=f"Cannot reassign job in status '{job.status}'")
    eng = db.get(User, payload.engineer_id)
    if not eng or not eng.active:
        raise HTTPException(status_code=404, detail="Target active engineer not found")

    prev_eng_id = job.engineer_id
    job.engineer_id = eng.id
    job.language_used = eng.preferred_language
    db.add(
        AgentAction(
            job_id=job.id,
            actor="manager" if current_user.role == "manager" else "system",
            action_type="admin_reassign_job",
            input={"assigned_by": current_user.id, "from_engineer_id": prev_eng_id, "to_engineer_id": eng.id},
            output={"job_number": job.job_number, "engineer_name": eng.name},
            status="done",
            duration_ms=3,
        )
    )
    db.commit()
    return {"id": job.id, "job_number": job.job_number, "engineer_id": eng.id, "engineer_name": eng.name}


@router.get("/jobs/{job_id}")
def admin_get_job_detail(
    job_id: int,
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles("manager", "admin")),
) -> dict[str, Any]:
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    snapshot = build_draft_snapshot(db, job)
    actions = db.scalars(select(AgentAction).where(AgentAction.job_id == job.id).order_by(AgentAction.id.asc())).all()
    transcripts: list[dict[str, Any]] = []
    if job.voice_session_id:
        t_rows = db.scalars(
            select(Transcript).where(Transcript.session_id == job.voice_session_id).order_by(Transcript.id.asc())
        ).all()
        transcripts = [
            {"id": t.id, "speaker": t.speaker, "text": t.text, "created_at": t.created_at.isoformat()}
            for t in t_rows
        ]
    return {
        "job": {
            **snapshot,
            "engineer_id": job.engineer_id,
            "engineer_name": job.engineer.name if job.engineer else "",
            "language_used": job.language_used,
            "started_at": job.started_at.isoformat(),
            "closed_at": job.closed_at.isoformat() if job.closed_at else None,
            "is_seeded": job.is_seeded,
            "mock_integrations": ["MOCK ERP STOCK", "MOCK OEM CLAIMS"],
        },
        "actions": [
            {
                "id": a.id,
                "actor": a.actor,
                "action_type": a.action_type,
                "input": a.input,
                "output": a.output,
                "status": a.status,
                "duration_ms": a.duration_ms,
                "created_at": a.created_at.isoformat(),
            }
            for a in actions
        ],
        "transcripts": transcripts,
    }


# --- Users ---

@router.get("/users")
def list_users(
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles("manager", "admin")),
) -> list[dict[str, Any]]:
    users = db.scalars(select(User).order_by(User.role.asc(), User.name.asc())).all()
    jobs = db.scalars(select(Job)).all()
    out: list[dict[str, Any]] = []
    for u in users:
        u_jobs = [j for j in jobs if j.engineer_id == u.id]
        closed = sum(1 for j in u_jobs if j.status in {"closed", "closed_pending_approval"})
        out.append(
            {
                "id": u.id,
                "name": u.name,
                "email": u.email,
                "phone": u.phone,
                "role": u.role,
                "preferred_language": u.preferred_language,
                "manager_id": u.manager_id,
                "active": u.active,
                "discount_limit_pct": u.discount_limit_pct,
                "jobs_total": len(u_jobs),
                "jobs_closed": closed,
            }
        )
    return out


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> dict[str, Any]:
    if not payload.email and not payload.phone:
        raise HTTPException(status_code=400, detail="Email or phone is required")
    dup_clauses = []
    if payload.email:
        dup_clauses.append(User.email == payload.email)
    if payload.phone:
        dup_clauses.append(User.phone == payload.phone)
    dup = db.scalar(select(User).where(or_(*dup_clauses)))
    if dup:
        raise HTTPException(status_code=409, detail="User with same email or phone already exists")
    u = User(
        name=payload.name,
        email=payload.email,
        phone=payload.phone,
        password_hash=hash_secret(payload.secret),
        role=payload.role,
        preferred_language=payload.preferred_language,
        manager_id=payload.manager_id,
        discount_limit_pct=payload.discount_limit_pct,
        active=True,
    )
    db.add(u)
    db.flush()
    db.add(
        AgentAction(
            actor="system",
            action_type="admin_create_user",
            input={"created_by": admin_user.id, "role": u.role},
            output={"user_id": u.id, "name": u.name},
            status="done",
            duration_ms=2,
        )
    )
    db.commit()
    return {"id": u.id, "name": u.name, "role": u.role, "email": u.email, "phone": u.phone, "active": u.active}


@router.put("/users/{user_id}")
def update_user(
    user_id: int,
    payload: UserUpdate,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> dict[str, Any]:
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(status_code=404, detail="User not found")
    if payload.name is not None:
        u.name = payload.name
    if payload.phone is not None:
        u.phone = payload.phone
    if payload.role is not None:
        u.role = payload.role
    if payload.preferred_language is not None:
        u.preferred_language = payload.preferred_language
    if payload.manager_id is not None:
        u.manager_id = payload.manager_id
    if payload.active is not None:
        u.active = payload.active
    if payload.discount_limit_pct is not None:
        u.discount_limit_pct = payload.discount_limit_pct
    if payload.new_secret:
        u.password_hash = hash_secret(payload.new_secret)
    db.add(
        AgentAction(
            actor="system",
            action_type="admin_update_user",
            input={"updated_by": admin_user.id, "target_user_id": u.id},
            output={"active": u.active, "role": u.role},
            status="done",
            duration_ms=2,
        )
    )
    db.commit()
    return {"id": u.id, "name": u.name, "role": u.role, "active": u.active, "discount_limit_pct": u.discount_limit_pct}


# --- Customers, Products, Assets ---

@router.get("/customers")
def list_customers(
    q: str = "",
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("manager", "admin")),
) -> list[dict[str, Any]]:
    rows = db.scalars(select(Customer).order_by(Customer.name.asc())).all()
    ql = q.strip().lower()
    out: list[dict[str, Any]] = []
    for c in rows:
        if ql and ql not in c.name.lower() and ql not in c.phone and ql not in c.city.lower():
            continue
        out.append(
            {
                "id": c.id,
                "name": c.name,
                "phone": c.phone,
                "address": c.address,
                "city": c.city,
                "preferred_language": c.preferred_language,
                "assets": [
                    {
                        "id": a.id,
                        "product_id": a.product_id,
                        "model": a.product.model if a.product else "",
                        "category": a.product.category if a.product else "",
                        "serial_number": a.serial_number,
                        "purchase_date": a.purchase_date.isoformat(),
                        "warranty_end": a.warranty_end.isoformat(),
                        "amc_active": a.amc_active,
                        "amc_end": a.amc_end.isoformat() if a.amc_end else None,
                    }
                    for a in c.assets
                ],
            }
        )
    return out


@router.post("/customers", status_code=status.HTTP_201_CREATED)
def create_customer(
    payload: CustomerPayload,
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("admin")),
) -> dict[str, Any]:
    c = Customer(**payload.model_dump())
    db.add(c)
    db.commit()
    db.refresh(c)
    return {"id": c.id, **payload.model_dump()}


@router.put("/customers/{customer_id}")
def update_customer(
    customer_id: int,
    payload: CustomerPayload,
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("admin")),
) -> dict[str, Any]:
    c = db.get(Customer, customer_id)
    if not c:
        raise HTTPException(status_code=404, detail="Customer not found")
    for k, v in payload.model_dump().items():
        setattr(c, k, v)
    db.commit()
    return {"id": c.id, **payload.model_dump()}


@router.post("/customers/import-csv")
async def import_customers_csv(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("admin")),
) -> dict[str, Any]:
    """Import customers and optional asset serial + warranty dates from CSV."""
    text = (await file.read()).decode("utf-8", errors="ignore")
    reader = csv.DictReader(io.StringIO(text))
    imported_customers = 0
    imported_assets = 0
    default_prod = db.scalar(select(Product).limit(1))

    for row in reader:
        name = (row.get("name") or "").strip()
        phone = (row.get("phone") or "").strip()
        if not name or not phone:
            continue
        cust = db.scalar(select(Customer).where(Customer.phone == phone))
        if not cust:
            cust = Customer(
                name=name,
                phone=phone,
                address=(row.get("address") or "").strip(),
                city=(row.get("city") or "").strip(),
                preferred_language=(row.get("preferred_language") or "Hinglish").strip(),
            )
            db.add(cust)
            db.flush()
            imported_customers += 1

        serial = (row.get("serial_number") or "").strip()
        if serial and not db.scalar(select(Asset).where(Asset.serial_number == serial)):
            model_name = (row.get("model") or "").strip()
            prod = db.scalar(select(Product).where(Product.model == model_name)) if model_name else default_prod
            if not prod:
                prod = default_prod
            if prod:
                p_date = date.fromisoformat((row.get("purchase_date") or date.today().isoformat()).strip())
                w_end = date.fromisoformat((row.get("warranty_end") or date.today().isoformat()).strip())
                db.add(
                    Asset(
                        customer_id=cust.id,
                        product_id=prod.id,
                        serial_number=serial,
                        purchase_date=p_date,
                        warranty_start=p_date,
                        warranty_end=w_end,
                        amc_active=str(row.get("amc_active", "")).lower() in {"true", "1", "yes"},
                    )
                )
                imported_assets += 1
    db.commit()
    return {"imported_customers": imported_customers, "imported_assets": imported_assets}


@router.get("/products")
def list_products(
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("manager", "admin")),
) -> list[dict[str, Any]]:
    prods = db.scalars(select(Product).order_by(Product.category.asc())).all()
    return [
        {
            "id": p.id,
            "category": p.category,
            "model": p.model,
            "warranty_months_product": p.warranty_months_product,
            "warranty_months_compressor": p.warranty_months_compressor,
            "component_warranties": p.component_warranties,
        }
        for p in prods
    ]


@router.get("/assets")
def list_assets(
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("manager", "admin")),
) -> list[dict[str, Any]]:
    assets = db.scalars(select(Asset).order_by(Asset.id.desc())).all()
    return [
        {
            "id": a.id,
            "customer_id": a.customer_id,
            "customer_name": a.customer.name if a.customer else "",
            "product_id": a.product_id,
            "model": a.product.model if a.product else "",
            "serial_number": a.serial_number,
            "purchase_date": a.purchase_date.isoformat(),
            "warranty_end": a.warranty_end.isoformat(),
            "amc_active": a.amc_active,
            "amc_end": a.amc_end.isoformat() if a.amc_end else None,
        }
        for a in assets
    ]


@router.post("/assets", status_code=status.HTTP_201_CREATED)
def create_asset(
    payload: AssetPayload,
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("admin")),
) -> dict[str, Any]:
    if db.scalar(select(Asset).where(Asset.serial_number == payload.serial_number)):
        raise HTTPException(status_code=409, detail="Serial number already exists")
    a = Asset(**payload.model_dump())
    db.add(a)
    db.commit()
    db.refresh(a)
    return {"id": a.id, "serial_number": a.serial_number}


# --- Parts & Inventory [MOCK ERP] ---

@router.get("/parts")
def list_parts(
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("manager", "admin")),
) -> dict[str, Any]:
    parts = db.scalars(select(Part).order_by(Part.name.asc())).all()
    reorders = db.scalars(
        select(AgentAction)
        .where(AgentAction.action_type == "reorder_suggestion")
        .order_by(AgentAction.created_at.desc())
        .limit(20)
    ).all()
    movements = db.scalars(
        select(JobPart).order_by(JobPart.created_at.desc()).limit(30)
    ).all()
    return {
        "mock_erp_badge": True,
        "parts": [
            {
                "id": p.id,
                "part_code": p.part_code,
                "name": p.name,
                "aliases": p.aliases,
                "unit_price": p.unit_price,
                "stock_qty": p.stock_qty,
                "reorder_level": p.reorder_level,
                "below_reorder": p.stock_qty <= p.reorder_level,
                "covered_under_warranty": p.covered_under_warranty,
                "component_type": p.component_type,
            }
            for p in parts
        ],
        "reorder_suggestions": [
            {"id": r.id, "job_id": r.job_id, "created_at": r.created_at.isoformat(), **r.output}
            for r in reorders
        ],
        "recent_movements": [
            {
                "id": m.id,
                "job_id": m.job_id,
                "job_number": m.job.job_number if m.job else "",
                "part_name": m.part.name if m.part else "",
                "qty": -m.qty,
                "unit_price": m.unit_price,
                "created_at": m.created_at.isoformat(),
            }
            for m in movements
        ],
    }


@router.post("/parts", status_code=status.HTTP_201_CREATED)
def create_part(
    payload: PartPayload,
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("admin")),
) -> dict[str, Any]:
    if db.scalar(select(Part).where(Part.part_code == payload.part_code)):
        raise HTTPException(status_code=409, detail="Part code already exists")
    p = Part(**payload.model_dump())
    db.add(p)
    db.commit()
    db.refresh(p)
    return {"id": p.id, **payload.model_dump()}


@router.put("/parts/{part_id}")
def update_part(
    part_id: int,
    payload: PartPayload,
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("admin")),
) -> dict[str, Any]:
    p = db.get(Part, part_id)
    if not p:
        raise HTTPException(status_code=404, detail="Part not found")
    for k, v in payload.model_dump().items():
        setattr(p, k, v)
    db.commit()
    return {"id": p.id, **payload.model_dump()}


# --- Policies & Document Requirements ---

@router.get("/policies")
def list_policies(
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("manager", "admin")),
) -> list[dict[str, Any]]:
    rows = db.scalars(select(Policy).order_by(Policy.key.asc())).all()
    return [
        {
            "id": p.id,
            "key": p.key,
            "value": p.value,
            "description": p.description,
            "version": p.version,
            "updated_at": p.updated_at.isoformat(),
        }
        for p in rows
    ]


@router.put("/policies/{policy_key}")
def update_policy(
    policy_key: str,
    payload: PolicyUpdate,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> dict[str, Any]:
    p = db.scalar(select(Policy).where(Policy.key == policy_key))
    if not p:
        p = Policy(key=policy_key, value=payload.value, description=payload.description or "", version=1, updated_by=admin_user.id)
        db.add(p)
    else:
        p.value = payload.value
        if payload.description is not None:
            p.description = payload.description
        p.version += 1
        p.updated_by = admin_user.id
    db.add(
        AgentAction(
            actor="system",
            action_type="policy_updated",
            input={"key": policy_key, "updated_by": admin_user.id},
            output={"value": payload.value, "version": p.version},
            status="done",
            duration_ms=2,
        )
    )
    db.commit()
    return {"id": p.id, "key": p.key, "value": p.value, "version": p.version}


@router.get("/document-requirements")
def list_doc_requirements(
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("manager", "admin")),
) -> list[dict[str, Any]]:
    rows = db.scalars(select(DocumentRequirement).order_by(DocumentRequirement.job_type_key.asc())).all()
    return [
        {
            "id": r.id,
            "job_type_key": r.job_type_key,
            "required_doc_types": r.required_doc_types,
            "required_fields": r.required_fields,
            "description": r.description,
        }
        for r in rows
    ]


@router.put("/document-requirements/{job_type_key}")
def upsert_doc_requirement(
    job_type_key: str,
    payload: DocReqPayload,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> dict[str, Any]:
    r = db.scalar(select(DocumentRequirement).where(DocumentRequirement.job_type_key == job_type_key))
    if not r:
        r = DocumentRequirement(**payload.model_dump())
        db.add(r)
    else:
        r.required_doc_types = payload.required_doc_types
        r.required_fields = payload.required_fields
        r.description = payload.description
    db.add(
        AgentAction(
            actor="system",
            action_type="doc_requirement_updated",
            input={"job_type_key": job_type_key, "updated_by": admin_user.id},
            output=payload.model_dump(),
            status="done",
            duration_ms=2,
        )
    )
    db.commit()
    return {"id": r.id, **payload.model_dump()}


# --- Agent Config (versioned; always_require_readback is locked True) ---

@router.get("/agent-config")
def get_agent_config(
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("manager", "admin")),
) -> dict[str, Any]:
    versions = db.scalars(select(AgentConfig).order_by(AgentConfig.version.desc())).all()
    current = versions[0] if versions else None
    if not current:
        raise HTTPException(status_code=404, detail="Agent config missing")
    return {
        "current": {
            "id": current.id,
            "persona_name": current.persona_name,
            "voice_name": current.voice_name,
            "languages_enabled": current.languages_enabled,
            "system_prompt_extra": current.system_prompt_extra,
            "confidence_threshold": current.confidence_threshold,
            "always_require_readback": True,  # Fixed True, locked
            "enabled_tools": current.enabled_tools,
            "greeting_style": current.greeting_style,
            "version": current.version,
            "updated_at": current.updated_at.isoformat(),
        },
        "history": [
            {
                "version": v.version,
                "persona_name": v.persona_name,
                "voice_name": v.voice_name,
                "confidence_threshold": v.confidence_threshold,
                "updated_at": v.updated_at.isoformat(),
            }
            for v in versions[:10]
        ],
    }


@router.put("/agent-config")
def update_agent_config(
    payload: AgentConfigUpdate,
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> dict[str, Any]:
    latest = db.scalar(select(AgentConfig).order_by(AgentConfig.version.desc()).limit(1))
    next_ver = (latest.version + 1) if latest else 1
    cfg = AgentConfig(
        persona_name=payload.persona_name,
        voice_name=payload.voice_name,
        languages_enabled=payload.languages_enabled,
        system_prompt_extra=payload.system_prompt_extra,
        confidence_threshold=payload.confidence_threshold,
        always_require_readback=True,  # Guardrail cannot be disabled
        enabled_tools=payload.enabled_tools,
        greeting_style=payload.greeting_style,
        updated_by=admin_user.id,
        version=next_ver,
    )
    db.add(cfg)
    db.add(
        AgentAction(
            actor="system",
            action_type="agent_config_updated",
            input={"updated_by": admin_user.id},
            output={"version": next_ver, "persona_name": cfg.persona_name, "voice_name": cfg.voice_name},
            status="done",
            duration_ms=2,
        )
    )
    db.commit()
    return {"version": cfg.version, "always_require_readback": True, **payload.model_dump()}


# --- Audit Log & Settings ---

@router.get("/audit-log")
def list_audit_log(
    actor: Optional[str] = None,
    action_type: Optional[str] = None,
    job_id: Optional[int] = None,
    limit: int = 100,
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("manager", "admin")),
) -> list[dict[str, Any]]:
    stmt = select(AgentAction).order_by(AgentAction.created_at.desc(), AgentAction.id.desc())
    if actor:
        stmt = stmt.where(AgentAction.actor == actor)
    if action_type:
        stmt = stmt.where(AgentAction.action_type == action_type)
    if job_id:
        stmt = stmt.where(AgentAction.job_id == job_id)
    rows = db.scalars(stmt.limit(limit)).all()
    return [
        {
            "id": a.id,
            "job_id": a.job_id,
            "session_id": a.session_id,
            "actor": a.actor,
            "action_type": a.action_type,
            "input": a.input,
            "output": a.output,
            "status": a.status,
            "duration_ms": a.duration_ms,
            "created_at": a.created_at.isoformat(),
        }
        for a in rows
    ]


@router.get("/settings")
def get_system_settings(
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("manager", "admin")),
) -> dict[str, Any]:
    s = db.scalar(select(SystemSettings).limit(1))
    if not s:
        raise HTTPException(status_code=404, detail="Settings missing")
    return {
        "company_name": s.company_name,
        "cost_per_job_baseline_inr": s.cost_per_job_baseline_inr,
        "manual_baseline_seconds": s.manual_baseline_seconds,
        "voice_baseline_seconds": s.voice_baseline_seconds,
        "claim_rejection_baseline_pct": s.claim_rejection_baseline_pct,
        "demo_mode": s.demo_mode,
        "mocked_integrations": [
            {"name": "ERP Stock & Purchase Reorder", "status": "MOCKED (SQLite)"},
            {"name": "OEM Warranty Claims & Customer Invoicing", "status": "MOCKED (Local DB)"},
            {"name": "Calendar Follow-up & Pub/Sub Push", "status": "MOCKED (In-Process Bus)"},
        ],
    }


@router.put("/settings")
def update_system_settings(
    payload: SystemSettingsUpdate,
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("admin")),
) -> dict[str, Any]:
    s = db.scalar(select(SystemSettings).limit(1))
    if not s:
        s = SystemSettings(**payload.model_dump())
        db.add(s)
    else:
        for k, v in payload.model_dump().items():
            setattr(s, k, v)
    db.commit()
    return payload.model_dump()

