"""Approvals queue and real-time SSE notification stream."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user, require_roles
from app.db import get_db
from app.domain.approvals import apply_approval_decision, approval_bus
from app.models import Approval, Job, User
from app.schemas import ApprovalDecisionRequest

router = APIRouter(tags=["approvals"])


@router.get("/api/approvals")
def list_approvals(
    status_filter: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("manager", "admin", "engineer")),
) -> list[dict[str, Any]]:
    """List approval requests (team-scoped for manager, own jobs for engineer, all for admin)."""
    stmt = select(Approval).order_by(Approval.requested_at.desc(), Approval.id.desc())
    if status_filter:
        stmt = stmt.where(Approval.status == status_filter)
    if current_user.role == "engineer":
        stmt = stmt.where(Approval.requested_by == current_user.id)
    elif current_user.role == "manager":
        team_ids = [
            u.id
            for u in db.scalars(select(User).where(User.manager_id == current_user.id)).all()
        ]
        if team_ids:
            stmt = stmt.where((Approval.approver_id == current_user.id) | (Approval.requested_by.in_(team_ids)))

    rows = db.scalars(stmt).all()
    out: list[dict[str, Any]] = []
    for a in rows:
        job = db.get(Job, a.job_id)
        out.append(
            {
                "id": a.id,
                "job_id": a.job_id,
                "job_number": job.job_number if job else "",
                "job_status": job.status if job else "",
                "customer_name": job.customer.name if job and job.customer else "",
                "total_amount": job.total_amount if job else 0.0,
                "requested_by": a.requested_by,
                "requester_name": a.requester.name if a.requester else "",
                "approver_id": a.approver_id,
                "type": a.type,
                "reason": a.reason,
                "requested_value": a.requested_value,
                "status": a.status,
                "decision_note": a.decision_note,
                "requested_at": a.requested_at.isoformat(),
                "decided_at": a.decided_at.isoformat() if a.decided_at else None,
            }
        )
    return out


@router.post("/api/approvals/{approval_id}/decision")
def decide_approval(
    approval_id: int,
    payload: ApprovalDecisionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("manager", "admin")),
) -> dict[str, Any]:
    """Approve or reject a pending request and resume the job-closing workflow."""
    appr = db.get(Approval, approval_id)
    if not appr:
        raise HTTPException(status_code=404, detail="Approval not found")
    try:
        return apply_approval_decision(db, appr, current_user, payload.decision, payload.note)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/api/events")
async def sse_events(
    request: Request,
    current_user: User = Depends(get_current_user),
):
    """Server-Sent Events stream pushing approval updates to engineer/manager clients."""
    q = approval_bus.subscribe(current_user.id)

    async def event_stream():
        try:
            yield f"data: {json.dumps({'type': 'connected', 'user_id': current_user.id})}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(q.get(), timeout=20.0)
                    yield f"data: {json.dumps(event)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            approval_bus.unsubscribe(current_user.id, q)

    return StreamingResponse(event_stream(), media_type="text/event-stream")

