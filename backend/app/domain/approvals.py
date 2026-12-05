"""Approval domain helpers and real-time event broadcaster."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AgentAction, Approval, Job, User


class ApprovalEventBus:
    """In-process pub/sub notifying connected engineer WebSockets/SSE of manager decisions."""

    def __init__(self) -> None:
        self._queues: dict[int, list[asyncio.Queue[dict[str, Any]]]] = {}

    def subscribe(self, engineer_id: int) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._queues.setdefault(engineer_id, []).append(q)
        return q

    def unsubscribe(self, engineer_id: int, q: asyncio.Queue[dict[str, Any]]) -> None:
        queues = self._queues.get(engineer_id, [])
        if q in queues:
            queues.remove(q)

    def publish_sync(self, engineer_id: int, event: dict[str, Any]) -> None:
        for q in list(self._queues.get(engineer_id, [])):
            q.put_nowait(event)


approval_bus = ApprovalEventBus()


def create_approval_request(
    db: Session,
    job: Job,
    requester: User,
    approval_type: str,
    reason: str,
    requested_value: str,
    session_id: int | None = None,
) -> Approval:
    """Create or update a pending manager approval for a job."""
    approver_id = requester.manager_id
    if not approver_id:
        mgr = db.scalar(select(User).where(User.role == "manager", User.active == True).limit(1))  # noqa: E712
        approver_id = mgr.id if mgr else None

    existing = db.scalar(
        select(Approval).where(
            Approval.job_id == job.id,
            Approval.type == approval_type,
            Approval.status == "pending",
        )
    )
    if existing:
        existing.reason = reason
        existing.requested_value = requested_value
        db.flush()
        return existing

    approval = Approval(
        job_id=job.id,
        requested_by=requester.id,
        approver_id=approver_id,
        type=approval_type,
        reason=reason,
        requested_value=requested_value,
        status="pending",
    )
    db.add(approval)
    db.flush()
    return approval


def apply_approval_decision(
    db: Session,
    approval: Approval,
    manager: User,
    decision: str,
    note: str = "",
) -> dict[str, Any]:
    """Approve or reject a pending request and resume the job-closing workflow."""
    if approval.status != "pending":
        raise ValueError(f"Approval #{approval.id} is already {approval.status}")

    approval.status = decision
    approval.decision_note = note
    approval.approver_id = manager.id
    approval.decided_at = datetime.now(timezone.utc)

    job = db.get(Job, approval.job_id)
    if not job:
        raise ValueError(f"Job {approval.job_id} not found")

    if decision == "approved":
        if approval.type == "goodwill":
            job.warranty_decision = "goodwill"
            job.billing_type = "warranty_claim"
            job.total_amount = 0.0
        # Check if any other pending approvals remain on this job
        other_pending = db.scalar(
            select(Approval).where(
                Approval.job_id == job.id,
                Approval.id != approval.id,
                Approval.status == "pending",
            )
        )
        if not other_pending and job.status == "closed_pending_approval":
            job.status = "closed"
    else:
        # Rejected discount -> revert discount to 0 and recalculate total, release job as closed
        if approval.type == "discount":
            job.discount_pct = 0.0
            job.total_amount = round(job.parts_total + job.labour_charge, 2)
        if job.status == "closed_pending_approval":
            job.status = "closed"

    db.add(
        AgentAction(
            job_id=job.id,
            session_id=job.voice_session_id,
            actor="manager",
            action_type=f"approval_{decision}",
            input={"approval_id": approval.id, "type": approval.type, "note": note},
            output={"job_status": job.status, "total_amount": job.total_amount},
            status="done",
            duration_ms=5,
        )
    )

    # Update workflow checkpoint if present
    from app.domain.workflow import resume_after_approval

    resume_after_approval(db, job.id, decision, note)
    db.commit()

    event = {
        "type": "approval_update",
        "approval_id": approval.id,
        "job_id": job.id,
        "job_number": job.job_number,
        "status": decision,
        "note": note,
        "job_status": job.status,
        "total_amount": job.total_amount,
    }
    approval_bus.publish_sync(job.engineer_id, event)
    return event

