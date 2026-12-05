"""LangGraph deterministic job-closing workflow with DB checkpointing and HITL approval."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.approvals import create_approval_request
from app.domain.claims import generate_claim_or_invoice_record
from app.domain.inventory import deduct_parts_for_job, restore_parts_for_job
from app.domain.rules import (
    JobDraftState,
    check_discount,
    check_stock,
    compute_totals,
    missing_requirements,
)
from app.models import (
    AgentAction,
    Approval,
    DocumentRequirement,
    Job,
    JobDocument,
    JobPart,
    Part,
    Policy,
    User,
    WorkflowCheckpoint,
)


class JobCloseState(TypedDict, total=False):
    job_id: int
    stage: str  # collecting|validating|awaiting_documents|proposed|confirmed|executing|awaiting_approval|closed|closed_pending_approval
    missing_fields: list[str]
    missing_docs: list[str]
    needs_approval: bool
    approval_reasons: list[str]
    totals: dict[str, float]
    readback_summary: str
    error: str


def _load_policies_map(db: Session) -> dict[str, Any]:
    return {p.key: p.value for p in db.scalars(select(Policy)).all()}


def _load_doc_requirements_map(db: Session) -> dict[str, dict[str, Any]]:
    rows = db.scalars(select(DocumentRequirement)).all()
    if not rows:
        return {}
    return {
        r.job_type_key: {
            "required_doc_types": list(r.required_doc_types or []),
            "required_fields": list(r.required_fields or []),
            "description": r.description,
        }
        for r in rows
    }


def build_draft_snapshot(db: Session, job: Job) -> dict[str, Any]:
    """Serialize full current job draft including parts, documents, missing items, and totals."""
    policies = _load_policies_map(db)
    req_map = _load_doc_requirements_map(db)
    default_labour = float(policies.get("default_paid_labour_charge", 650.0))

    part_rows = db.scalars(select(JobPart).where(JobPart.job_id == job.id)).all()
    doc_rows = db.scalars(select(JobDocument).where(JobDocument.job_id == job.id)).all()

    parts_data: list[dict[str, Any]] = []
    for jp in part_rows:
        p = db.get(Part, jp.part_id)
        parts_data.append(
            {
                "id": jp.id,
                "part_id": jp.part_id,
                "part_code": p.part_code if p else "",
                "name": p.name if p else f"Part #{jp.part_id}",
                "component_type": p.component_type if p else None,
                "qty": jp.qty,
                "unit_price": jp.unit_price,
                "serial_number_of_old_part": jp.serial_number_of_old_part,
                "serial_number_of_new_part": jp.serial_number_of_new_part,
            }
        )

    draft_state = JobDraftState(
        customer_id=job.customer_id,
        asset_id=job.asset_id,
        issue_description=job.issue_description or "",
        resolution=job.resolution or "",
        warranty_decision=job.warranty_decision,
        billing_type=job.billing_type,
        labour_charge=job.labour_charge,
        discount_pct=job.discount_pct,
        parts=parts_data,
        uploaded_doc_types=[d.doc_type for d in doc_rows],
        verified_doc_types=[d.doc_type for d in doc_rows if d.verified],
    )
    req_check = missing_requirements(draft_state, req_map or None)
    totals = compute_totals(draft_state, default_paid_labour=default_labour)
    approvals = db.scalars(select(Approval).where(Approval.job_id == job.id)).all()

    return {
        "job_id": job.id,
        "job_number": job.job_number,
        "status": job.status,
        "customer_id": job.customer_id,
        "customer_name": job.customer.name if job.customer else "",
        "asset_id": job.asset_id,
        "asset_serial": job.asset.serial_number if job.asset else "",
        "product_model": job.asset.product.model if job.asset and job.asset.product else "",
        "issue_description": job.issue_description or "",
        "resolution": job.resolution or "",
        "warranty_decision": job.warranty_decision,
        "billing_type": job.billing_type,
        "parts": parts_data,
        "documents": [
            {
                "id": d.id,
                "doc_type": d.doc_type,
                "verified": d.verified,
                "extracted_data": d.extracted_data,
            }
            for d in doc_rows
        ],
        "required_doc_types": req_check["required_doc_types"],
        "missing_docs": req_check["missing_docs"],
        "missing_fields": req_check["missing_fields"],
        "is_complete": req_check["is_complete"],
        "job_type_key": req_check["job_type_key"],
        "labour_charge": totals["labour_charge"],
        "parts_total": totals["parts_total"],
        "discount_pct": totals["discount_pct"],
        "discount_amount": totals["discount_amount"],
        "total_amount": totals["total_amount"],
        "oem_claim_amount": totals["oem_claim_amount"],
        "claim_ready": job.claim_ready,
        "errors_caught_count": job.errors_caught_count,
        "approvals": [
            {
                "id": a.id,
                "type": a.type,
                "status": a.status,
                "requested_value": a.requested_value,
                "reason": a.reason,
                "decision_note": a.decision_note,
            }
            for a in approvals
        ],
    }


def _save_checkpoint(db: Session, job_id: int, stage: str, state_data: dict[str, Any]) -> None:
    thread_id = f"job-{job_id}"
    cp = db.scalar(select(WorkflowCheckpoint).where(WorkflowCheckpoint.thread_id == thread_id))
    if not cp:
        cp = WorkflowCheckpoint(
            thread_id=thread_id,
            job_id=job_id,
            state_name=stage,
            state_data=state_data,
        )
        db.add(cp)
    else:
        cp.state_name = stage
        cp.state_data = state_data
    db.flush()


def get_checkpoint(db: Session, job_id: int) -> WorkflowCheckpoint | None:
    return db.scalar(select(WorkflowCheckpoint).where(WorkflowCheckpoint.job_id == job_id))


def resume_after_approval(db: Session, job_id: int, decision: str, note: str = "") -> None:
    """Update checkpoint when manager approves/rejects a paused job."""
    cp = get_checkpoint(db, job_id)
    if cp:
        data = dict(cp.state_data or {})
        data["approval_decision"] = decision
        data["approval_note"] = note
        cp.state_name = "closed"
        cp.state_data = data
        db.flush()


def _build_validation_graph():
    """LangGraph state machine for validating and preparing the read-back proposal."""

    def validate_node(state: JobCloseState) -> JobCloseState:
        if state.get("missing_fields") or state.get("missing_docs"):
            return {**state, "stage": "awaiting_documents"}
        return {**state, "stage": "proposed"}

    graph = StateGraph(JobCloseState)
    graph.add_node("validate", validate_node)
    graph.add_edge(START, "validate")
    graph.add_edge("validate", END)
    return graph.compile()


_VALIDATION_GRAPH = _build_validation_graph()


def propose_job_close(db: Session, job_id: int, actor_user: User, session_id: int | None = None) -> dict[str, Any]:
    """Validate draft, check stock & discount limits, transition job to 'proposed', and build read-back."""
    job = db.get(Job, job_id)
    if not job:
        return {"ok": False, "error": f"Job #{job_id} not found"}
    if job.status in {"closed", "closed_pending_approval"}:
        return {"ok": False, "error": f"Job {job.job_number} is already {job.status}."}

    snapshot = build_draft_snapshot(db, job)
    policies = _load_policies_map(db)
    max_eng_disc = float(policies.get("max_discount_pct_engineer", 10.0))
    max_mgr_disc = float(policies.get("max_discount_pct_manager", 25.0))

    # Validate stock availability before proposing
    stock_errors: list[str] = []
    for item in snapshot["parts"]:
        part = db.get(Part, item["part_id"])
        if not part:
            stock_errors.append(f"Part ID {item['part_id']} missing")
            continue
        st = check_stock(part, item["qty"])
        if not st["available"]:
            stock_errors.append(st["reason"])

    if stock_errors:
        _save_checkpoint(db, job.id, "validating", {"errors": stock_errors})
        return {"ok": False, "error": "; ".join(stock_errors), "draft": snapshot}

    # Check discount policy
    disc_res = check_discount({"discount_pct": snapshot["discount_pct"]}, actor_user, max_eng_disc, max_mgr_disc)
    if not disc_res["valid"]:
        return {"ok": False, "error": disc_res["reason"], "draft": snapshot}

    lang_state = _VALIDATION_GRAPH.invoke(
        {
            "job_id": job.id,
            "stage": "validating",
            "missing_fields": snapshot["missing_fields"],
            "missing_docs": snapshot["missing_docs"],
            "needs_approval": disc_res["needs_approval"] or (job.warranty_decision == "goodwill"),
        }
    )

    if lang_state["stage"] == "awaiting_documents":
        job.status = "draft"
        _save_checkpoint(
            db,
            job.id,
            "awaiting_documents",
            {"missing_fields": snapshot["missing_fields"], "missing_docs": snapshot["missing_docs"]},
        )
        db.commit()
        return {
            "ok": False,
            "stage": "awaiting_documents",
            "missing_fields": snapshot["missing_fields"],
            "missing_docs": snapshot["missing_docs"],
            "error": "Job draft is incomplete. Collect missing fields/documents before proposing.",
            "draft": snapshot,
        }

    # All requirements satisfied -> transition to proposed!
    parts_summary = ", ".join(f"{p['name']} x{p['qty']}" for p in snapshot["parts"]) or "No parts replaced"
    billing_label = {
        "warranty_claim": "Warranty Claim (Customer pays Rs 0)",
        "amc": "AMC Visit (Customer pays Rs 0)",
        "paid": f"Paid Job (Customer pays Rs {snapshot['total_amount']:.0f})",
    }.get(snapshot["billing_type"] or "paid", "Paid Job")

    disc_note = f", Discount {snapshot['discount_pct']:.0f}%" if snapshot["discount_pct"] > 0 else ""
    approval_note = " (Note: Manager approval needed for discount/goodwill)" if lang_state.get("needs_approval") else ""
    readback = (
        f"Customer: {snapshot['customer_name']} | Unit: {snapshot['product_model']} ({snapshot['asset_serial']}) | "
        f"Issue: {snapshot['issue_description']} | Parts: {parts_summary} | "
        f"Billing: {billing_label}{disc_note}{approval_note}."
    )

    job.status = "proposed"
    job.labour_charge = snapshot["labour_charge"]
    job.parts_total = snapshot["parts_total"]
    job.total_amount = snapshot["total_amount"]
    job.claim_ready = snapshot["is_complete"]

    _save_checkpoint(
        db,
        job.id,
        "proposed",
        {"readback_summary": readback, "totals": {"total_amount": snapshot["total_amount"]}},
    )
    db.commit()

    return {
        "ok": True,
        "stage": "proposed",
        "draft_id": job.id,
        "readback_summary": readback,
        "needs_approval": lang_state.get("needs_approval", False),
        "draft": build_draft_snapshot(db, job),
    }


def confirm_job_close(
    db: Session,
    job_id: int,
    actor_user: User,
    session_id: int | None = None,
) -> dict[str, Any]:
    """Commit a proposed job transactionally (idempotent). Never skips 'proposed'."""
    job = db.get(Job, job_id)
    if not job:
        return {"ok": False, "error": f"Job #{job_id} not found"}

    # Idempotency: repeated confirm on already closed job does not double-deduct stock
    if job.status in {"closed", "closed_pending_approval"}:
        return {
            "ok": True,
            "already_committed": True,
            "status": job.status,
            "job_number": job.job_number,
            "draft": build_draft_snapshot(db, job),
        }

    if job.status != "proposed":
        return {
            "ok": False,
            "error": (
                f"Cannot commit job {job.job_number} from state '{job.status}'. "
                "You must call propose_job_close and read the summary back first."
            ),
        }

    snapshot = build_draft_snapshot(db, job)
    policies = _load_policies_map(db)
    max_eng_disc = float(policies.get("max_discount_pct_engineer", 10.0))
    max_mgr_disc = float(policies.get("max_discount_pct_manager", 25.0))
    goodwill_req = bool(policies.get("goodwill_requires_approval", True))
    default_labour = float(policies.get("default_paid_labour_charge", 650.0))

    totals = compute_totals(snapshot, default_paid_labour=default_labour)
    disc_res = check_discount({"discount_pct": snapshot["discount_pct"]}, actor_user, max_eng_disc, max_mgr_disc)

    needs_approval = False
    approval_items: list[tuple[str, str, str]] = []
    if disc_res["needs_approval"]:
        needs_approval = True
        approval_items.append(("discount", disc_res["reason"], f"{snapshot['discount_pct']:.1f}%"))
    if job.warranty_decision == "goodwill" and goodwill_req:
        needs_approval = True
        approval_items.append(("goodwill", "Post-warranty goodwill coverage requested", "Goodwill"))

    # Also check if an approval was already requested earlier in the session and is still pending
    existing_pending = db.scalars(
        select(Approval).where(Approval.job_id == job.id, Approval.status == "pending")
    ).all()
    if existing_pending:
        needs_approval = True

    try:
        # 1. Deduct stock atomically
        inv_res = deduct_parts_for_job(db, job.id, snapshot["parts"], session_id=session_id)

        # 2. Update job fields & status
        job.labour_charge = totals["labour_charge"]
        job.parts_total = totals["parts_total"]
        job.discount_pct = totals["discount_pct"]
        job.total_amount = totals["total_amount"]
        job.claim_ready = snapshot["is_complete"]
        job.closed_at = datetime.now(timezone.utc)
        job.status = "closed_pending_approval" if needs_approval else "closed"

        # 3. Create approvals if required
        created_approvals: list[dict[str, Any]] = []
        for a_type, a_reason, a_val in approval_items:
            appr = create_approval_request(db, job, actor_user, a_type, a_reason, a_val, session_id=session_id)
            created_approvals.append({"id": appr.id, "type": appr.type, "status": appr.status, "value": appr.requested_value})

        # 4. Generate mock claim / invoice action
        claim_rec = generate_claim_or_invoice_record(db, job, totals, session_id=session_id)

        # 5. Checkpoint workflow state
        cp_stage = "awaiting_approval" if needs_approval else "closed"
        _save_checkpoint(
            db,
            job.id,
            cp_stage,
            {
                "committed_at": job.closed_at.isoformat(),
                "totals": totals,
                "deducted": inv_res["deducted"],
                "claim_or_invoice": claim_rec,
            },
        )
        db.commit()
    except Exception as exc:
        db.rollback()
        return {"ok": False, "error": f"Transactional commit failed: {exc}"}

    return {
        "ok": True,
        "already_committed": False,
        "status": job.status,
        "job_number": job.job_number,
        "totals": totals,
        "inventory": inv_res,
        "claim_or_invoice": claim_rec,
        "approvals": created_approvals,
        "draft": build_draft_snapshot(db, job),
    }


def undo_last_commit(
    db: Session,
    job_id: int,
    actor_user: User,
    session_id: int | None = None,
    cancel_job: bool = False,
) -> dict[str, Any]:
    """Reverse the last commit if the job has not yet been approved by a manager."""
    job = db.get(Job, job_id)
    if not job:
        return {"ok": False, "error": f"Job #{job_id} not found"}

    if job.status not in {"closed", "closed_pending_approval"}:
        # If still in draft/proposed, revert proposed -> draft
        if job.status == "proposed":
            job.status = "draft"
            _save_checkpoint(db, job.id, "collecting", {"reopened_from": "proposed"})
            db.commit()
            return {"ok": True, "action": "reverted_proposal_to_draft", "status": job.status, "draft": build_draft_snapshot(db, job)}
        return {"ok": False, "error": f"Nothing committed to undo for job {job.job_number} (status: {job.status})."}

    approved = db.scalar(select(Approval).where(Approval.job_id == job.id, Approval.status == "approved"))
    if approved:
        return {"ok": False, "error": "Cannot undo: manager has already approved this job."}

    part_rows = db.scalars(select(JobPart).where(JobPart.job_id == job.id)).all()
    restored = restore_parts_for_job(
        db,
        job.id,
        [{"part_id": jp.part_id, "qty": jp.qty} for jp in part_rows],
        session_id=session_id,
    )

    # Cancel any pending approvals
    for appr in db.scalars(select(Approval).where(Approval.job_id == job.id, Approval.status == "pending")).all():
        appr.status = "rejected"
        appr.decision_note = "Cancelled by engineer undo"
        appr.decided_at = datetime.now(timezone.utc)

    job.status = "cancelled" if cancel_job else "draft"
    job.closed_at = None
    _save_checkpoint(db, job.id, "collecting" if not cancel_job else "cancelled", {"undone_by": actor_user.id})

    db.add(
        AgentAction(
            job_id=job.id,
            session_id=session_id,
            actor="engineer",
            action_type="undo_last_action",
            input={"job_id": job.id, "cancel_job": cancel_job},
            output={"new_status": job.status, "restored_parts": restored},
            status="done",
            duration_ms=4,
        )
    )
    db.commit()
    return {
        "ok": True,
        "action": "undone",
        "status": job.status,
        "restored_parts": restored,
        "draft": build_draft_snapshot(db, job),
    }

