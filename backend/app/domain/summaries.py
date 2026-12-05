"""Facts-grounded daily summary generator using Gemini Flash."""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, time, timezone
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.knowledge.local_provider import _build_genai_client
from app.models import Approval, DailySummary, Job, User, VoiceSession

logger = logging.getLogger(__name__)


def build_daily_facts(db: Session, target_date: date, engineer_id: Optional[int] = None) -> dict[str, Any]:
    """Assemble verified DB metrics for a date and optional engineer scope."""
    start_dt = datetime.combine(target_date, time.min, tzinfo=timezone.utc)
    end_dt = datetime.combine(target_date, time.max, tzinfo=timezone.utc)

    query = select(Job).where(Job.started_at >= start_dt, Job.started_at <= end_dt)
    if engineer_id is not None:
        query = query.where(Job.engineer_id == engineer_id)
    jobs = db.scalars(query).all()

    closed_jobs = [j for j in jobs if j.status in {"closed", "closed_pending_approval"}]
    claim_ready_count = sum(1 for j in closed_jobs if j.claim_ready)
    errors_caught = sum(j.errors_caught_count for j in jobs)
    total_revenue = round(sum(j.total_amount for j in closed_jobs), 2)
    warranty_claims = sum(1 for j in closed_jobs if j.billing_type == "warranty_claim")
    paid_jobs = sum(1 for j in closed_jobs if j.billing_type == "paid")
    amc_jobs = sum(1 for j in closed_jobs if j.billing_type == "amc")

    pending_approvals = db.scalars(
        select(Approval).where(Approval.status == "pending")
    ).all()

    vs_query = select(VoiceSession).where(VoiceSession.started_at >= start_dt, VoiceSession.started_at <= end_dt)
    if engineer_id is not None:
        vs_query = vs_query.where(VoiceSession.engineer_id == engineer_id)
    sessions = db.scalars(vs_query).all()
    avg_latency = round(
        sum(s.avg_response_latency_ms for s in sessions if s.avg_response_latency_ms > 0)
        / max(1, sum(1 for s in sessions if s.avg_response_latency_ms > 0)),
        1,
    )

    return {
        "date": target_date.isoformat(),
        "scope": "engineer" if engineer_id else "team",
        "engineer_id": engineer_id,
        "total_jobs_touched": len(jobs),
        "jobs_closed": len(closed_jobs),
        "claim_ready_count": claim_ready_count,
        "claim_ready_pct": round((claim_ready_count / max(1, len(closed_jobs))) * 100.0, 1) if closed_jobs else 0.0,
        "errors_caught_on_site": errors_caught,
        "warranty_claims": warranty_claims,
        "paid_jobs": paid_jobs,
        "amc_jobs": amc_jobs,
        "total_billed_inr": total_revenue,
        "pending_approvals_count": len(pending_approvals),
        "voice_sessions_count": len(sessions),
        "avg_latency_ms": avg_latency,
    }


def generate_daily_summary(
    db: Session,
    target_date: Optional[date] = None,
    engineer_id: Optional[int] = None,
) -> DailySummary:
    """Generate and persist a DailySummary grounded strictly in DB facts."""
    target_date = target_date or date.today()
    facts = build_daily_facts(db, target_date, engineer_id=engineer_id)
    scope = facts["scope"]

    eng_name = ""
    if engineer_id:
        u = db.get(User, engineer_id)
        eng_name = u.name if u else f"Engineer #{engineer_id}"

    settings = get_settings()
    client = _build_genai_client()
    summary_text = ""
    if client is not None:
        try:
            prompt = (
                "Write a concise, factual daily field-service manager summary in 3-4 sentences in plain English. "
                "Use ONLY the JSON facts provided below. Do not invent any numbers or customer names.\n\n"
                f"FACTS:\n{json.dumps(facts, indent=2)}"
            )
            resp = client.models.generate_content(
                model=settings.gemini_flash_model,
                contents=prompt,
            )
            summary_text = (resp.text or "").strip()
        except Exception as exc:
            logger.warning("Gemini summary fallback to deterministic text: %s", exc)

    if not summary_text:
        prefix = f"{eng_name} ({target_date.isoformat()})" if eng_name else f"Team Summary ({target_date.isoformat()})"
        summary_text = (
            f"{prefix}: {facts['jobs_closed']} jobs closed out of {facts['total_jobs_touched']} active, "
            f"with {facts['claim_ready_pct']}% claim-ready on first submission and "
            f"{facts['errors_caught_on_site']} errors caught on site. "
            f"Billing split: {facts['paid_jobs']} paid (Rs {facts['total_billed_inr']:.0f}), "
            f"{facts['warranty_claims']} warranty claims, {facts['amc_jobs']} AMC visits; "
            f"{facts['pending_approvals_count']} approvals currently pending."
        )

    row = DailySummary(
        date=target_date,
        scope=scope,
        engineer_id=engineer_id,
        text=summary_text,
        metrics=facts,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row

