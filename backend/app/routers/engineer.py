"""Engineer mobile PWA endpoints."""

from __future__ import annotations

from datetime import date, datetime, time, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import require_roles
from app.db import get_db
from app.domain.workflow import build_draft_snapshot, confirm_job_close, undo_last_commit
from app.live.text_agent import run_text_agent_turn
from app.models import (
    AgentAction,
    AgentConfig,
    Asset,
    Customer,
    Job,
    Transcript,
    User,
    VoiceSession,
)
from app.schemas import StartJobRequest, TextAgentTurnRequest

router = APIRouter(prefix="/api/engineer", tags=["engineer"])


def _serialize_job_summary(job: Job) -> dict[str, Any]:
    return {
        "id": job.id,
        "job_number": job.job_number,
        "engineer_id": job.engineer_id,
        "engineer_name": job.engineer.name if job.engineer else "",
        "customer_id": job.customer_id,
        "customer_name": job.customer.name if job.customer else "",
        "customer_address": job.customer.address if job.customer else "",
        "customer_phone": job.customer.phone if job.customer else "",
        "asset_id": job.asset_id,
        "asset_serial": job.asset.serial_number if job.asset else "",
        "product_model": job.asset.product.model if job.asset and job.asset.product else "",
        "product_category": job.asset.product.category if job.asset and job.asset.product else "",
        "status": job.status,
        "issue_description": job.issue_description,
        "resolution": job.resolution,
        "warranty_decision": job.warranty_decision,
        "billing_type": job.billing_type,
        "labour_charge": job.labour_charge,
        "parts_total": job.parts_total,
        "discount_pct": job.discount_pct,
        "total_amount": job.total_amount,
        "language_used": job.language_used,
        "started_at": job.started_at.isoformat(),
        "closed_at": job.closed_at.isoformat() if job.closed_at else None,
        "claim_ready": job.claim_ready,
        "errors_caught_count": job.errors_caught_count,
        "is_seeded": job.is_seeded,
    }


def _assert_job_access(job: Job, user: User) -> None:
    if user.role == "engineer" and job.engineer_id != user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this job")


@router.get("/jobs")
def list_engineer_jobs(
    scope: str = "all",
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("engineer", "manager", "admin")),
) -> list[dict[str, Any]]:
    """List assigned and historical jobs for the engineer."""
    stmt = select(Job)
    if current_user.role == "engineer":
        stmt = stmt.where(Job.engineer_id == current_user.id)
    if scope == "today":
        start = datetime.combine(date.today(), time.min, tzinfo=timezone.utc)
        stmt = stmt.where(Job.started_at >= start)
    jobs = db.scalars(stmt.order_by(Job.started_at.desc(), Job.id.desc())).all()
    return [_serialize_job_summary(j) for j in jobs]


@router.get("/jobs/{job_id}")
def get_engineer_job_detail(
    job_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("engineer", "manager", "admin")),
) -> dict[str, Any]:
    """Return full job record, draft validation, documents, approvals, transcript, and actions."""
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    _assert_job_access(job, current_user)

    snapshot = build_draft_snapshot(db, job)
    actions = db.scalars(
        select(AgentAction).where(AgentAction.job_id == job.id).order_by(AgentAction.id.asc())
    ).all()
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
        **_serialize_job_summary(job),
        "draft": snapshot,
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


@router.post("/jobs", status_code=status.HTTP_201_CREATED)
def start_job(
    payload: StartJobRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("engineer", "manager", "admin")),
) -> dict[str, Any]:
    """Create a new draft job for a customer and asset."""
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
            raise HTTPException(status_code=400, detail="Invalid asset for customer")

    count = db.query(Job).count() + 1
    job = Job(
        job_number=f"JOB-{date.today().strftime('%Y%m')}-{count:04d}",
        engineer_id=current_user.id,
        customer_id=cust.id,
        asset_id=asset_id,
        status="draft",
        issue_description=payload.issue_description,
        language_used=payload.language_used or current_user.preferred_language,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return {**_serialize_job_summary(job), "draft": build_draft_snapshot(db, job)}


@router.post("/jobs/{job_id}/confirm")
def confirm_job_endpoint(
    job_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("engineer", "manager", "admin")),
) -> dict[str, Any]:
    """Authoritative tap-to-confirm endpoint for noisy field environments."""
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    _assert_job_access(job, current_user)
    res = confirm_job_close(db, job_id, current_user, session_id=job.voice_session_id)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Cannot confirm job"))
    return res


@router.post("/jobs/{job_id}/undo")
def undo_job_endpoint(
    job_id: int,
    cancel_job: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("engineer", "manager", "admin")),
) -> dict[str, Any]:
    """Undo last commit on a job if not yet approved."""
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    _assert_job_access(job, current_user)
    res = undo_last_commit(db, job_id, current_user, session_id=job.voice_session_id, cancel_job=cancel_job)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Cannot undo job"))
    return res


@router.get("/stats")
def get_engineer_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("engineer", "manager", "admin")),
) -> dict[str, Any]:
    """Home screen stats: jobs closed today, open drafts, pending approvals."""
    today_start = datetime.combine(date.today(), time.min, tzinfo=timezone.utc)
    jobs = db.scalars(select(Job).where(Job.engineer_id == current_user.id)).all()
    closed_today = sum(
        1
        for j in jobs
        if j.status in {"closed", "closed_pending_approval"}
        and j.closed_at
        and (j.closed_at.replace(tzinfo=timezone.utc) if j.closed_at.tzinfo is None else j.closed_at) >= today_start
    )
    open_drafts = sum(1 for j in jobs if j.status in {"draft", "proposed"})
    pending_approval = sum(1 for j in jobs if j.status == "closed_pending_approval")
    cfg = db.scalar(select(AgentConfig).order_by(AgentConfig.version.desc()).limit(1))
    return {
        "closed_today": closed_today,
        "open_drafts": open_drafts,
        "pending_approval": pending_approval,
        "total_jobs": len(jobs),
        "agent_name": cfg.persona_name if cfg else "Gayatri",
        "voice_name": cfg.voice_name if cfg else "Kore",
    }


@router.get("/customers")
def list_engineer_customers(
    q: str = "",
    db: Session = Depends(get_db),
    _current_user: User = Depends(require_roles("engineer", "manager", "admin")),
) -> list[dict[str, Any]]:
    """List customers and their installed units for quick selection."""
    customers = db.scalars(select(Customer).order_by(Customer.name.asc())).all()
    ql = q.strip().lower()
    out: list[dict[str, Any]] = []
    for c in customers:
        if ql and ql not in c.name.lower() and ql not in c.phone:
            continue
        out.append(
            {
                "id": c.id,
                "name": c.name,
                "phone": c.phone,
                "address": c.address,
                "city": c.city,
                "assets": [
                    {
                        "id": a.id,
                        "serial_number": a.serial_number,
                        "model": a.product.model if a.product else "",
                        "category": a.product.category if a.product else "",
                        "warranty_end": a.warranty_end.isoformat(),
                        "amc_active": a.amc_active,
                    }
                    for a in c.assets
                ],
            }
        )
    return out


@router.post("/agent-turn")
def post_agent_turn(
    payload: TextAgentTurnRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("engineer", "manager", "admin")),
) -> dict[str, Any]:
    """Text-mode conversational turn sharing the same tools and workflow as live voice."""
    if payload.job_id:
        job = db.get(Job, payload.job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")
        _assert_job_access(job, current_user)
    if payload.session_id:
        vs = db.get(VoiceSession, payload.session_id)
        if vs and current_user.role == "engineer" and vs.engineer_id != current_user.id:
            raise HTTPException(status_code=403, detail="Not authorized for this session")

    return run_text_agent_turn(
        db=db,
        engineer=current_user,
        text=payload.text,
        job_id=payload.job_id,
        session_id=payload.session_id,
        customer_id=payload.customer_id,
        language_hint=payload.language_hint,
    )

