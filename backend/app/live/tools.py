"""Declarative tool registry and deterministic server-side executors for JobSaathi."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import date
from difflib import SequenceMatcher
from typing import Any, Callable, Generic, Optional, TypeVar

from google.genai import types
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.approvals import create_approval_request
from app.domain.rules import (
    check_discount,
    check_stock,
    check_warranty,
    find_duplicate_job,
)
from app.domain.workflow import (
    build_draft_snapshot,
    confirm_job_close,
    propose_job_close,
    undo_last_commit,
)
from app.knowledge.provider import get_knowledge_provider
from app.models import (
    AgentAction,
    AgentConfig,
    Asset,
    Customer,
    Job,
    JobPart,
    Part,
    Policy,
    User,
    VoiceSession,
)

HONORIFICS = {"ji", "sahab", "saheb", "sir", "madam", "maam", "bhai", "mrs", "mr", "ms", "shri", "smt"}


def _normalize_name(text: str) -> str:
    tokens = [
        t.strip(".,?!'\"()").lower()
        for t in (text or "").split()
        if t.strip(".,?!'\"()").lower() not in HONORIFICS
    ]
    return " ".join(tokens)


@dataclass
class SessionContext:
    """In-memory session context synchronized with DB on every tool call."""

    engineer: User
    session_id: Optional[int] = None
    job_id: Optional[int] = None
    customer_id: Optional[int] = None
    asset_id: Optional[int] = None
    language: str = "Hinglish"
    pending_events: list[dict[str, Any]] = field(default_factory=list)
    errors_flagged_keys: set[str] = field(default_factory=set)


# --- Pydantic argument schemas ---


class FindCustomerArgs(BaseModel):
    query: str = Field(..., min_length=1, description="Spoken customer name or phone fragment")


class GetAssetsArgs(BaseModel):
    customer_id: int = Field(..., ge=1)


class FindPartArgs(BaseModel):
    spoken_name: str = Field(..., min_length=1, description="Part name or Hindi/Hinglish alias")


class CheckWarrantyArgs(BaseModel):
    asset_id: int = Field(..., ge=1)
    component: Optional[str] = Field(default=None, description="Optional part name or component type")
    issue_description: Optional[str] = Field(default="", description="Optional reported fault to check exclusions")


class FindDuplicateJobArgs(BaseModel):
    asset_id: int = Field(..., ge=1)
    issue: str = Field(default="", description="Short fault summary")


class SearchKnowledgeArgs(BaseModel):
    question: str = Field(..., min_length=2)


class DraftPartInput(BaseModel):
    part_id: Optional[int] = None
    part_name: Optional[str] = None
    qty: int = Field(default=1, ge=1)
    serial_number_of_old_part: Optional[str] = None
    serial_number_of_new_part: Optional[str] = None


class UpdateJobDraftArgs(BaseModel):
    customer_id: Optional[int] = None
    asset_id: Optional[int] = None
    issue_description: Optional[str] = None
    resolution: Optional[str] = None
    billing_type: Optional[str] = Field(default=None, description="warranty_claim | paid | amc")
    warranty_decision: Optional[str] = Field(default=None, description="in_warranty | out_of_warranty | goodwill | amc")
    labour_charge: Optional[float] = Field(default=None, ge=0)
    discount_pct: Optional[float] = Field(default=None, ge=0, le=100)
    parts: Optional[list[DraftPartInput]] = None
    replace_parts: bool = False
    is_correction: bool = False


class RequestDocumentArgs(BaseModel):
    doc_type: str = Field(..., description="serial_plate_photo | faulty_part_photo | invoice_copy | customer_signoff | other")
    reason: str = Field(..., min_length=2)


class CheckStockArgs(BaseModel):
    part_id: int = Field(..., ge=1)
    qty: int = Field(default=1, ge=1)


class ProposeJobCloseArgs(BaseModel):
    job_id: Optional[int] = None


class ConfirmJobCloseArgs(BaseModel):
    draft_id: Optional[int] = None


class RequestApprovalArgs(BaseModel):
    type: str = Field(..., description="discount | goodwill | out_of_policy")
    reason: str = Field(..., min_length=2)
    value: str = Field(..., min_length=1)


class UndoLastActionArgs(BaseModel):
    cancel_job: bool = False


class ScheduleFollowupArgs(BaseModel):
    job_id: Optional[int] = None
    type: str = Field(..., description="amc_renewal | revisit | inspection")
    date: str = Field(..., description="ISO date YYYY-MM-DD")


# --- Tool metadata registry (also usable by ADK / Gemini Enterprise wrappers) ---


TArgs = TypeVar("TArgs", bound=BaseModel)


@dataclass
class ToolSpec(Generic[TArgs]):
    name: str
    description: str
    args_model: type[TArgs]
    executor: Callable[[Session, SessionContext, TArgs], dict[str, Any]]


def _get_or_create_active_job(db: Session, ctx: SessionContext) -> Optional[Job]:
    if ctx.job_id:
        job = db.get(Job, ctx.job_id)
        if job and job.engineer_id != ctx.engineer.id and ctx.engineer.role == "engineer":
            raise PermissionError("Not authorized to access another engineer's job.")
        if job:
            return job
    if not ctx.customer_id:
        return None
    asset_id = ctx.asset_id
    if not asset_id:
        assets = db.scalars(select(Asset).where(Asset.customer_id == ctx.customer_id)).all()
        if len(assets) == 1:
            asset_id = assets[0].id
            ctx.asset_id = asset_id
        else:
            return None
    # Reuse existing open draft for same engineer + asset if one exists
    existing = db.scalar(
        select(Job).where(
            Job.engineer_id == ctx.engineer.id,
            Job.customer_id == ctx.customer_id,
            Job.asset_id == asset_id,
            Job.status.in_(["draft", "proposed"]),
        ).order_by(Job.id.desc())
    )
    if existing:
        ctx.job_id = existing.id
        return existing

    count = db.query(Job).count() + 1
    job = Job(
        job_number=f"JOB-{date.today().strftime('%Y%m')}-{count:04d}",
        engineer_id=ctx.engineer.id,
        customer_id=ctx.customer_id,
        asset_id=asset_id,
        status="draft",
        language_used=ctx.language,
        voice_session_id=ctx.session_id,
    )
    db.add(job)
    db.flush()
    ctx.job_id = job.id
    return job


def _exec_find_customer(db: Session, ctx: SessionContext, args: FindCustomerArgs) -> dict[str, Any]:
    q_raw = args.query.strip()
    q_norm = _normalize_name(q_raw) or q_raw.lower()
    customers = db.scalars(select(Customer)).all()

    scored: list[tuple[float, Customer]] = []
    for c in customers:
        c_norm = _normalize_name(c.name)
        c_tokens = c_norm.split()
        name_lower = c.name.lower()
        q_tokens = q_norm.split()
        if q_raw.isdigit() and q_raw in c.phone:
            score = 1.0
        elif q_norm and (q_norm == c_norm or (len(q_tokens) >= 2 and q_norm in c_norm)):
            score = 0.98
        elif q_norm and any(qt == ct for qt in q_tokens for ct in c_tokens):
            score = 0.94
        elif q_norm and (q_norm in c_norm or q_norm in name_lower):
            score = 0.76
        else:
            best_tok = max((SequenceMatcher(None, q_norm, t).ratio() for t in c_tokens), default=0.0)
            full_ratio = SequenceMatcher(None, q_norm, c_norm).ratio()
            score = max(best_tok, full_ratio)
        if score >= 0.55:
            scored.append((round(score, 3), c))

    scored.sort(key=lambda x: x[0], reverse=True)
    if not scored:
        return {
            "ok": True,
            "matches": [],
            "speak_hint": f"No customer matched '{args.query}'. Ask the engineer for the customer's full name or phone number.",
        }

    top_matches = [
        {
            "customer_id": c.id,
            "name": c.name,
            "phone": c.phone,
            "address": c.address,
            "city": c.city,
            "confidence": sc,
        }
        for sc, c in scored[:4]
    ]
    if len(top_matches) == 1 or (top_matches[0]["confidence"] >= 0.85 and (len(top_matches) == 1 or top_matches[0]["confidence"] - top_matches[1]["confidence"] > 0.15)):
        ctx.customer_id = top_matches[0]["customer_id"]
        assets = db.scalars(select(Asset).where(Asset.customer_id == ctx.customer_id)).all()
        if len(assets) == 1:
            ctx.asset_id = assets[0].id
            _get_or_create_active_job(db, ctx)

    return {
        "ok": True,
        "matches": top_matches,
        "ambiguous": len(top_matches) > 1 and top_matches[0]["confidence"] - top_matches[1]["confidence"] <= 0.12,
        "speak_hint": (
            f"Found customer {top_matches[0]['name']}."
            if len(top_matches) == 1
            else "Multiple customers matched; confirm which customer before continuing."
        ),
    }


def _exec_get_assets_for_customer(db: Session, ctx: SessionContext, args: GetAssetsArgs) -> dict[str, Any]:
    cust = db.get(Customer, args.customer_id)
    if not cust:
        return {"ok": False, "error": "Customer not found", "speak_hint": "Customer not found. Please check the name."}
    ctx.customer_id = cust.id
    assets = db.scalars(select(Asset).where(Asset.customer_id == cust.id)).all()
    items = [
        {
            "asset_id": a.id,
            "serial_number": a.serial_number,
            "category": a.product.category if a.product else "",
            "model": a.product.model if a.product else "",
            "purchase_date": a.purchase_date.isoformat(),
            "warranty_end": a.warranty_end.isoformat(),
            "amc_active": a.amc_active,
            "amc_end": a.amc_end.isoformat() if a.amc_end else None,
        }
        for a in assets
    ]
    if len(items) == 1:
        ctx.asset_id = items[0]["asset_id"]
        _get_or_create_active_job(db, ctx)
    return {
        "ok": True,
        "customer_name": cust.name,
        "assets": items,
        "needs_disambiguation": len(items) > 1,
        "speak_hint": (
            f"{cust.name} has {len(items)} unit(s): "
            + (", ".join(f"{i['category']} ({i['serial_number']})" for i in items))
        ),
    }


def _exec_find_part(db: Session, _ctx: SessionContext, args: FindPartArgs) -> dict[str, Any]:
    q = args.spoken_name.strip().lower()
    parts = db.scalars(select(Part)).all()
    scored: list[tuple[float, Part]] = []
    for p in parts:
        candidates = [p.name.lower(), p.part_code.lower()] + [a.lower() for a in (p.aliases or [])]
        best = 0.0
        for cand in candidates:
            if q == cand:
                best = 1.0
                break
            if q in cand or cand in q:
                best = max(best, 0.92)
            else:
                best = max(best, SequenceMatcher(None, q, cand).ratio())
        if best >= 0.52:
            scored.append((round(best, 3), p))
    scored.sort(key=lambda x: x[0], reverse=True)
    matches = [
        {
            "part_id": p.id,
            "part_code": p.part_code,
            "name": p.name,
            "unit_price": p.unit_price,
            "stock_qty": p.stock_qty,
            "covered_under_warranty": p.covered_under_warranty,
            "component_type": p.component_type,
            "confidence": sc,
        }
        for sc, p in scored[:4]
    ]
    return {
        "ok": True,
        "matches": matches,
        "speak_hint": (
            f"Matched part {matches[0]['name']} (Rs {matches[0]['unit_price']:.0f}, stock {matches[0]['stock_qty']})."
            if matches
            else f"Could not match '{args.spoken_name}' in parts catalogue. Ask engineer to clarify part name."
        ),
    }


def _exec_check_warranty(db: Session, ctx: SessionContext, args: CheckWarrantyArgs) -> dict[str, Any]:
    asset = db.get(Asset, args.asset_id)
    if not asset:
        return {"ok": False, "error": "Asset not found", "speak_hint": "Asset record not found."}
    ctx.asset_id = asset.id
    ctx.customer_id = asset.customer_id
    job = _get_or_create_active_job(db, ctx)

    part_obj: Any = args.component
    if args.component:
        found = _exec_find_part(db, ctx, FindPartArgs(spoken_name=args.component))
        if found["matches"]:
            part_obj = db.get(Part, found["matches"][0]["part_id"])

    excl_pol = db.scalar(select(Policy).where(Policy.key == "warranty_exclusions"))
    exclusions = list(excl_pol.value) if excl_pol and isinstance(excl_pol.value, list) else None
    result = check_warranty(
        asset,
        part_or_component=part_obj,
        visit_date=date.today(),
        exclusions=exclusions,
        issue_description=args.issue_description or (job.issue_description if job else ""),
    )

    if job:
        job.warranty_decision = result["status"]
        if result["status"] == "out_of_warranty" and "warranty_expired" not in ctx.errors_flagged_keys:
            job.errors_caught_count += 1
            ctx.errors_flagged_keys.add("warranty_expired")
        if result["status"] == "amc" and not job.billing_type:
            job.billing_type = "amc"
        db.commit()
        ctx.pending_events.append({"type": "draft", "draft": build_draft_snapshot(db, job)})

    return {
        "ok": True,
        **result,
        "speak_hint": result["reason"],
    }


def _exec_find_duplicate_job(db: Session, ctx: SessionContext, args: FindDuplicateJobArgs) -> dict[str, Any]:
    asset = db.get(Asset, args.asset_id)
    if not asset:
        return {"ok": False, "error": "Asset not found", "speak_hint": "Asset not found."}
    pol = db.scalar(select(Policy).where(Policy.key == "repeat_visit_window_days"))
    window_days = int(pol.value) if pol else 30
    existing = db.scalars(select(Job).where(Job.asset_id == asset.id)).all()
    res = find_duplicate_job(
        customer_id=asset.customer_id,
        asset_id=asset.id,
        issue=args.issue,
        window_days=window_days,
        existing_jobs=existing,
        current_job_id=ctx.job_id,
    )
    if res["found"] and ctx.job_id and "duplicate_or_repeat" not in ctx.errors_flagged_keys:
        job = db.get(Job, ctx.job_id)
        if job:
            job.errors_caught_count += 1
            ctx.errors_flagged_keys.add("duplicate_or_repeat")
            db.commit()
    hint = (
        f"Recent job {res['matched_job_number']} found on this unit within {window_days} days. Confirm if this is a repeat visit."
        if res["found"]
        else "No recent duplicate or repeat visit found."
    )
    return {"ok": True, **res, "speak_hint": hint}


def _exec_search_knowledge(db: Session, _ctx: SessionContext, args: SearchKnowledgeArgs) -> dict[str, Any]:
    provider = get_knowledge_provider()
    hits = provider.search(db, args.question, top_k=3)
    if not hits:
        return {
            "ok": True,
            "snippets": [],
            "speak_hint": "No matching guidance found in the company knowledge base. Suggest checking with the manager.",
        }
    return {
        "ok": True,
        "snippets": hits,
        "speak_hint": f"From {hits[0]['title']}: {hits[0]['text'][:220]}",
    }


def _exec_update_job_draft(db: Session, ctx: SessionContext, args: UpdateJobDraftArgs) -> dict[str, Any]:
    if args.customer_id:
        ctx.customer_id = args.customer_id
    if args.asset_id:
        asset = db.get(Asset, args.asset_id)
        if not asset:
            return {"ok": False, "error": "Asset not found", "speak_hint": "Asset not found."}
        ctx.asset_id = asset.id
        ctx.customer_id = asset.customer_id

    job = _get_or_create_active_job(db, ctx)
    if not job:
        return {
            "ok": False,
            "error": "Select a customer and unit first before updating the job draft.",
            "speak_hint": "Ask which customer and unit this job is for first.",
        }
    if job.status in {"closed", "closed_pending_approval"}:
        return {
            "ok": False,
            "error": f"Job {job.job_number} is already {job.status}. Use undo_last_action first to modify it.",
            "speak_hint": "This job is already closed. Ask if they want to undo first.",
        }

    # Any edit reverts proposed -> draft so read-back must happen again!
    if job.status == "proposed":
        job.status = "draft"

    if args.issue_description is not None:
        job.issue_description = args.issue_description.strip()
    if args.resolution is not None:
        job.resolution = args.resolution.strip()
    if args.billing_type is not None:
        job.billing_type = args.billing_type
    if args.warranty_decision is not None:
        job.warranty_decision = args.warranty_decision
    if args.labour_charge is not None:
        job.labour_charge = float(args.labour_charge)
    if args.discount_pct is not None:
        job.discount_pct = float(args.discount_pct)
        pol = db.scalar(select(Policy).where(Policy.key == "max_discount_pct_engineer"))
        max_disc = float(pol.value) if pol else 10.0
        disc_check = check_discount({"discount_pct": job.discount_pct}, ctx.engineer, policy_max_engineer=max_disc)
        if disc_check["needs_approval"] and "discount_over_limit" not in ctx.errors_flagged_keys:
            job.errors_caught_count += 1
            ctx.errors_flagged_keys.add("discount_over_limit")

    if args.parts is not None:
        if args.replace_parts:
            db.query(JobPart).filter(JobPart.job_id == job.id).delete()
            db.flush()
        for p_in in args.parts:
            part_obj: Optional[Part] = None
            if p_in.part_id:
                part_obj = db.get(Part, p_in.part_id)
            elif p_in.part_name:
                found = _exec_find_part(db, ctx, FindPartArgs(spoken_name=p_in.part_name))
                if found["matches"]:
                    part_obj = db.get(Part, found["matches"][0]["part_id"])
            if not part_obj:
                return {
                    "ok": False,
                    "error": f"Part '{p_in.part_name or p_in.part_id}' not found in catalogue.",
                    "speak_hint": "Ask the engineer to repeat the part name.",
                }
            existing_jp = db.scalar(
                select(JobPart).where(JobPart.job_id == job.id, JobPart.part_id == part_obj.id)
            )
            if existing_jp:
                existing_jp.qty = p_in.qty
                if p_in.serial_number_of_old_part:
                    existing_jp.serial_number_of_old_part = p_in.serial_number_of_old_part
                if p_in.serial_number_of_new_part:
                    existing_jp.serial_number_of_new_part = p_in.serial_number_of_new_part
            else:
                db.add(
                    JobPart(
                        job_id=job.id,
                        part_id=part_obj.id,
                        qty=p_in.qty,
                        unit_price=part_obj.unit_price,
                        serial_number_of_old_part=p_in.serial_number_of_old_part,
                        serial_number_of_new_part=p_in.serial_number_of_new_part,
                    )
                )

    if args.is_correction and ctx.session_id:
        vs = db.get(VoiceSession, ctx.session_id)
        if vs:
            vs.corrections_count += 1

    db.flush()
    snapshot = build_draft_snapshot(db, job)
    job.parts_total = snapshot["parts_total"]
    job.labour_charge = snapshot["labour_charge"]
    job.total_amount = snapshot["total_amount"]
    db.commit()

    ctx.pending_events.append({"type": "draft", "draft": snapshot})
    missing_items = snapshot["missing_docs"] + snapshot["missing_fields"]
    hint = (
        "Draft updated. Everything required is present; call propose_job_close to read back."
        if snapshot["is_complete"]
        else f"Draft updated. Still missing: {missing_items[0]}."
    )
    return {
        "ok": True,
        "draft": snapshot,
        "missing_docs": snapshot["missing_docs"],
        "missing_fields": snapshot["missing_fields"],
        "speak_hint": hint,
    }


def _exec_request_document(_db: Session, ctx: SessionContext, args: RequestDocumentArgs) -> dict[str, Any]:
    ctx.pending_events.append(
        {"type": "request_document", "doc_type": args.doc_type, "reason": args.reason}
    )
    return {
        "ok": True,
        "doc_type": args.doc_type,
        "reason": args.reason,
        "speak_hint": f"Ask the engineer to capture and upload {args.doc_type.replace('_', ' ')}: {args.reason}",
    }


def _exec_check_stock(db: Session, _ctx: SessionContext, args: CheckStockArgs) -> dict[str, Any]:
    part = db.get(Part, args.part_id)
    if not part:
        return {"ok": False, "error": "Part not found", "speak_hint": "Part not found in inventory."}
    res = check_stock(part, args.qty)
    return {
        "ok": True,
        "part_id": part.id,
        "part_name": part.name,
        **res,
        "speak_hint": res["reason"],
    }


def _exec_propose_job_close(db: Session, ctx: SessionContext, args: ProposeJobCloseArgs) -> dict[str, Any]:
    job_id = args.job_id or ctx.job_id
    if not job_id:
        return {"ok": False, "error": "No active job draft to propose.", "speak_hint": "Collect customer and job details first."}
    res = propose_job_close(db, job_id, ctx.engineer, session_id=ctx.session_id)
    if res.get("draft"):
        ctx.pending_events.append({"type": "draft", "draft": res["draft"]})
    if res["ok"]:
        res["speak_hint"] = f"Read this back verbatim and ask to confirm: {res['readback_summary']}"
    else:
        missing = (res.get("missing_docs") or []) + (res.get("missing_fields") or [])
        res["speak_hint"] = f"Cannot propose yet. Ask for: {missing[0]}" if missing else res.get("error", "")
    return res


def _exec_confirm_job_close(db: Session, ctx: SessionContext, args: ConfirmJobCloseArgs) -> dict[str, Any]:
    job_id = args.draft_id or ctx.job_id
    if not job_id:
        return {"ok": False, "error": "No active job draft to confirm.", "speak_hint": "No active job found."}
    res = confirm_job_close(db, job_id, ctx.engineer, session_id=ctx.session_id)
    if res.get("draft"):
        ctx.pending_events.append({"type": "draft", "draft": res["draft"]})
    if res["ok"]:
        status_msg = (
            "Job closed and sent for manager approval."
            if res["status"] == "closed_pending_approval"
            else "Job closed, stock updated, and billing/claim recorded."
        )
        res["speak_hint"] = status_msg
    else:
        res["speak_hint"] = res.get("error", "Confirmation failed.")
    return res


def _exec_request_approval(db: Session, ctx: SessionContext, args: RequestApprovalArgs) -> dict[str, Any]:
    job = _get_or_create_active_job(db, ctx)
    if not job:
        return {"ok": False, "error": "No active job for approval request.", "speak_hint": "Identify customer and unit first."}
    appr = create_approval_request(
        db, job, ctx.engineer, args.type, args.reason, args.value, session_id=ctx.session_id
    )
    db.commit()
    snapshot = build_draft_snapshot(db, job)
    ctx.pending_events.append({"type": "draft", "draft": snapshot})
    return {
        "ok": True,
        "approval_id": appr.id,
        "status": appr.status,
        "type": appr.type,
        "requested_value": appr.requested_value,
        "speak_hint": f"Approval request #{appr.id} sent to manager for {args.type} ({args.value}). Inform the engineer.",
    }


def _exec_undo_last_action(db: Session, ctx: SessionContext, args: UndoLastActionArgs) -> dict[str, Any]:
    if not ctx.job_id:
        return {"ok": False, "error": "No active job in this session.", "speak_hint": "Nothing to undo."}
    res = undo_last_commit(db, ctx.job_id, ctx.engineer, session_id=ctx.session_id, cancel_job=args.cancel_job)
    if res.get("draft"):
        ctx.pending_events.append({"type": "draft", "draft": res["draft"]})
    res["speak_hint"] = (
        "Last commit undone and stock restored." if res["ok"] else res.get("error", "Cannot undo.")
    )
    return res


def _exec_schedule_followup(db: Session, ctx: SessionContext, args: ScheduleFollowupArgs) -> dict[str, Any]:
    job_id = args.job_id or ctx.job_id
    followup = {
        "job_id": job_id,
        "followup_type": args.type,
        "scheduled_date": args.date,
        "mock_calendar": True,
        "status": "scheduled_mock",
    }
    db.add(
        AgentAction(
            job_id=job_id,
            session_id=ctx.session_id,
            actor="agent",
            action_type="schedule_followup",
            input={"type": args.type, "date": args.date},
            output=followup,
            status="done",
            duration_ms=2,
        )
    )
    db.commit()
    return {
        "ok": True,
        **followup,
        "speak_hint": f"Follow-up ({args.type}) scheduled for {args.date}.",
    }


TOOL_REGISTRY: dict[str, ToolSpec[Any]] = {
    "find_customer": ToolSpec(
        name="find_customer",
        description="Match a spoken customer name or phone against the customer database.",
        args_model=FindCustomerArgs,
        executor=_exec_find_customer,
    ),
    "get_assets_for_customer": ToolSpec(
        name="get_assets_for_customer",
        description="List installed appliances and serial numbers for a customer.",
        args_model=GetAssetsArgs,
        executor=_exec_get_assets_for_customer,
    ),
    "find_part": ToolSpec(
        name="find_part",
        description="Match spoken spare part name or Hindi/Hinglish alias to the parts catalogue.",
        args_model=FindPartArgs,
        executor=_exec_find_part,
    ),
    "check_warranty": ToolSpec(
        name="check_warranty",
        description="Deterministically check warranty or AMC coverage for an asset and optional part/component.",
        args_model=CheckWarrantyArgs,
        executor=_exec_check_warranty,
    ),
    "find_duplicate_job": ToolSpec(
        name="find_duplicate_job",
        description="Check if the same asset had a recent duplicate or repeat visit within policy window.",
        args_model=FindDuplicateJobArgs,
        executor=_exec_find_duplicate_job,
    ),
    "search_knowledge": ToolSpec(
        name="search_knowledge",
        description="Search company service manuals, warranty policy, claim rules, and SOPs.",
        args_model=SearchKnowledgeArgs,
        executor=_exec_search_knowledge,
    ),
    "update_job_draft": ToolSpec(
        name="update_job_draft",
        description="Create or update the active job draft (issue, resolution, parts, serials, billing_type, discount). Set is_correction=true if engineer corrected a prior statement.",
        args_model=UpdateJobDraftArgs,
        executor=_exec_update_job_draft,
    ),
    "request_document": ToolSpec(
        name="request_document",
        description="Prompt the engineer UI to open camera/upload for a required proof photo or sign-off.",
        args_model=RequestDocumentArgs,
        executor=_exec_request_document,
    ),
    "check_stock": ToolSpec(
        name="check_stock",
        description="Check inventory availability and reorder status for a part.",
        args_model=CheckStockArgs,
        executor=_exec_check_stock,
    ),
    "propose_job_close": ToolSpec(
        name="propose_job_close",
        description="Validate all requirements and transition the draft to 'proposed' for spoken read-back.",
        args_model=ProposeJobCloseArgs,
        executor=_exec_propose_job_close,
    ),
    "confirm_job_close": ToolSpec(
        name="confirm_job_close",
        description="Commit a proposed job after engineer confirms the read-back summary.",
        args_model=ConfirmJobCloseArgs,
        executor=_exec_confirm_job_close,
    ),
    "request_approval": ToolSpec(
        name="request_approval",
        description="Create a pending manager approval request for discount above limit, goodwill, or out-of-policy exception.",
        args_model=RequestApprovalArgs,
        executor=_exec_request_approval,
    ),
    "undo_last_action": ToolSpec(
        name="undo_last_action",
        description="Reverse the last job commit (restores stock) if not yet approved by manager.",
        args_model=UndoLastActionArgs,
        executor=_exec_undo_last_action,
    ),
    "schedule_followup": ToolSpec(
        name="schedule_followup",
        description="Schedule a follow-up visit or AMC renewal reminder (mock calendar entry).",
        args_model=ScheduleFollowupArgs,
        executor=_exec_schedule_followup,
    ),
}


def execute_tool(
    db: Session,
    ctx: SessionContext,
    tool_name: str,
    raw_args: dict[str, Any],
) -> dict[str, Any]:
    """Validate arguments, check AgentConfig tool allowlist, execute deterministically, and log AgentAction."""
    t0 = time.perf_counter()
    spec = TOOL_REGISTRY.get(tool_name)
    if not spec:
        return {"ok": False, "error": f"Unknown tool '{tool_name}'", "speak_hint": "Tool not supported."}

    cfg = db.scalar(select(AgentConfig).order_by(AgentConfig.version.desc()).limit(1))
    if cfg and cfg.enabled_tools and tool_name not in cfg.enabled_tools:
        return {"ok": False, "error": f"Tool '{tool_name}' is disabled by admin.", "speak_hint": "This action is currently disabled."}

    try:
        parsed_args = spec.args_model.model_validate(raw_args or {})
    except ValidationError as exc:
        return {
            "ok": False,
            "error": f"Invalid arguments for {tool_name}: {exc.errors()[0]['msg']}",
            "speak_hint": "Ask the engineer to clarify the missing or unclear detail.",
        }

    result: dict[str, Any]
    try:
        result = spec.executor(db, ctx, parsed_args)
        status = "done" if result.get("ok", True) else "error"
    except Exception as exc:
        result = {"ok": False, "error": str(exc), "speak_hint": "Something went wrong checking that. Please try again."}
        status = "error"

    duration_ms = int((time.perf_counter() - t0) * 1000)
    db.add(
        AgentAction(
            job_id=ctx.job_id,
            session_id=ctx.session_id,
            actor="agent",
            action_type=tool_name,
            input=raw_args or {},
            output={k: v for k, v in result.items() if k != "draft"},
            status=status,
            duration_ms=duration_ms,
        )
    )
    db.commit()
    result["_duration_ms"] = duration_ms
    return result


def _json_schema_to_gemini_schema(node: dict[str, Any], defs: dict[str, Any]) -> types.Schema:
    """Convert Pydantic JSON schema into google.genai.types.Schema compatible with Live API."""
    if "$ref" in node:
        ref_name = node["$ref"].split("/")[-1]
        node = defs.get(ref_name, {})

    if "anyOf" in node:
        non_null = [opt for opt in node["anyOf"] if opt.get("type") != "null"]
        if non_null:
            merged = {**non_null[0]}
            if "description" in node and "description" not in merged:
                merged["description"] = node["description"]
            node = merged

    raw_type = str(node.get("type", "string")).upper()
    desc = node.get("description")

    if raw_type == "OBJECT":
        props: dict[str, types.Schema] = {}
        for k, v in (node.get("properties") or {}).items():
            props[k] = _json_schema_to_gemini_schema(v, defs)
        req = [r for r in (node.get("required") or []) if r in props]
        return types.Schema(
            type=types.Type.OBJECT,
            description=desc,
            properties=props or None,
            required=req or None,
        )
    if raw_type == "ARRAY":
        item_schema = _json_schema_to_gemini_schema(node.get("items") or {"type": "string"}, defs)
        return types.Schema(type=types.Type.ARRAY, description=desc, items=item_schema)

    type_map = {
        "STRING": types.Type.STRING,
        "INTEGER": types.Type.INTEGER,
        "NUMBER": types.Type.NUMBER,
        "BOOLEAN": types.Type.BOOLEAN,
    }
    return types.Schema(type=type_map.get(raw_type, types.Type.STRING), description=desc)


def build_gemini_tools(enabled_tools: Optional[list[str]] = None) -> list[types.Tool]:
    """Convert registered Pydantic tool specs into google-genai FunctionDeclarations."""
    declarations: list[types.FunctionDeclaration] = []
    for name, spec in TOOL_REGISTRY.items():
        if enabled_tools and name not in enabled_tools:
            continue
        raw_schema = spec.args_model.model_json_schema()
        defs = raw_schema.get("$defs") or {}
        g_schema = _json_schema_to_gemini_schema(raw_schema, defs)
        declarations.append(
            types.FunctionDeclaration(
                name=spec.name,
                description=spec.description,
                parameters=g_schema,
            )
        )
    return [types.Tool(function_declarations=declarations)]
