"""Dashboard KPIs, charts, CSV export, engineer rollups, and daily summaries."""

from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import require_roles
from app.db import get_db
from app.domain.summaries import generate_daily_summary
from app.models import (
    AgentAction,
    Approval,
    DailySummary,
    Job,
    JobPart,
    Part,
    SystemSettings,
    User,
    VoiceSession,
)

router = APIRouter(prefix="/api/reports", tags=["reports"])


class SummaryGenRequest(BaseModel):
    target_date: Optional[date] = None
    engineer_id: Optional[int] = None


def _parse_range(date_from: Optional[date], date_to: Optional[date]) -> tuple[datetime, datetime]:
    end_d = date_to or date.today()
    start_d = date_from or (end_d - timedelta(days=29))
    return (
        datetime.combine(start_d, time.min, tzinfo=timezone.utc),
        datetime.combine(end_d, time.max, tzinfo=timezone.utc),
    )


def _aware(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


@router.get("/dashboard")
def get_dashboard(
    date_from: Optional[date] = Query(default=None, alias="from"),
    date_to: Optional[date] = Query(default=None, alias="to"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("manager", "admin")),
) -> dict[str, Any]:
    start_dt, end_dt = _parse_range(date_from, date_to)
    settings_row = db.scalar(select(SystemSettings).limit(1))
    manual_sec = settings_row.manual_baseline_seconds if settings_row else 420
    voice_sec = settings_row.voice_baseline_seconds if settings_row else 65
    cost_baseline = settings_row.cost_per_job_baseline_inr if settings_row else 3.0

    jobs_stmt = select(Job).where(Job.started_at >= start_dt, Job.started_at <= end_dt)
    if current_user.role == "manager":
        team_ids = [u.id for u in db.scalars(select(User).where(User.manager_id == current_user.id)).all()]
        if team_ids:
            jobs_stmt = jobs_stmt.where(Job.engineer_id.in_(team_ids))

    jobs = db.scalars(jobs_stmt).all()
    closed_jobs = [j for j in jobs if j.status in {"closed", "closed_pending_approval"}]
    claim_ready = sum(1 for j in closed_jobs if j.claim_ready)
    claim_ready_pct = round((claim_ready / len(closed_jobs)) * 100.0, 1) if closed_jobs else 0.0
    errors_caught = sum(j.errors_caught_count for j in jobs)

    # Approvals metrics
    approvals = db.scalars(select(Approval)).all()
    pending_approvals = [a for a in approvals if a.status == "pending"]
    decided = [a for a in approvals if a.status in {"approved", "rejected"} and a.decided_at]
    turnaround_mins = [
        (_aware(a.decided_at) - _aware(a.requested_at)).total_seconds() / 60.0 for a in decided if a.decided_at
    ]
    avg_turnaround_min = round(sum(turnaround_mins) / len(turnaround_mins), 1) if turnaround_mins else 0.0

    # Voice session metrics
    sessions = db.scalars(
        select(VoiceSession).where(VoiceSession.started_at >= start_dt, VoiceSession.started_at <= end_dt)
    ).all()
    lat_avgs = [s.avg_response_latency_ms for s in sessions if s.avg_response_latency_ms > 0]
    lat_p95s = [s.p95_latency_ms for s in sessions if s.p95_latency_ms > 0]
    avg_latency_ms = round(sum(lat_avgs) / len(lat_avgs), 1) if lat_avgs else 0.0
    p95_latency_ms = round(max(lat_p95s), 1) if lat_p95s else 0.0
    interruptions = sum(s.interruptions_count for s in sessions)
    corrections = sum(s.corrections_count for s in sessions)

    # Financial & parts
    paid_revenue = round(sum(j.total_amount for j in closed_jobs if j.billing_type == "paid"), 2)
    claim_value = round(
        sum(j.parts_total + j.labour_charge for j in closed_jobs if j.billing_type == "warranty_claim"), 2
    )
    job_ids = [j.id for j in closed_jobs]
    parts_consumed = 0
    top_parts_counter: Counter[str] = Counter()
    if job_ids:
        for jp in db.scalars(select(JobPart).where(JobPart.job_id.in_(job_ids))).all():
            parts_consumed += jp.qty
            p = db.get(Part, jp.part_id)
            if p:
                top_parts_counter[p.name] += jp.qty

    # Time saved & cost per job (explicitly marked as illustrative assumption)
    minutes_saved_per_job = max(0.0, (manual_sec - voice_sec) / 60.0)
    total_hours_saved = round((len(closed_jobs) * minutes_saved_per_job) / 60.0, 1)
    session_costs = [s.estimated_cost_inr for s in sessions if s.estimated_cost_inr > 0]
    avg_cost_per_job = round(sum(session_costs) / len(session_costs), 2) if session_costs else cost_baseline

    # Charts
    by_day: dict[str, int] = defaultdict(int)
    by_engineer: Counter[str] = Counter()
    by_billing: Counter[str] = Counter()
    for j in closed_jobs:
        d_str = _aware(j.started_at).date().isoformat()
        by_day[d_str] += 1
        by_engineer[j.engineer.name if j.engineer else f"Eng #{j.engineer_id}"] += 1
        by_billing[j.billing_type or "unassigned"] += 1

    issues_caught_counter: Counter[str] = Counter()
    for a in db.scalars(select(AgentAction).where(AgentAction.created_at >= start_dt)).all():
        if a.action_type == "check_warranty" and a.output.get("status") == "out_of_warranty":
            issues_caught_counter["Expired warranty caught"] += 1
        elif a.action_type == "find_duplicate_job" and a.output.get("found"):
            issues_caught_counter["Duplicate / repeat visit"] += 1
        elif a.action_type == "request_approval":
            issues_caught_counter["Out-of-policy discount/goodwill"] += 1
        elif a.action_type == "upload_document" and a.output.get("serial_mismatch"):
            issues_caught_counter["Serial plate mismatch"] += 1

    return {
        "range": {"from": start_dt.date().isoformat(), "to": end_dt.date().isoformat()},
        "kpis": {
            "jobs_closed": len(closed_jobs),
            "jobs_total": len(jobs),
            "claim_ready_pct": claim_ready_pct,
            "errors_caught_on_site": errors_caught,
            "pending_approvals": len(pending_approvals),
            "avg_approval_turnaround_min": avg_turnaround_min,
            "avg_response_latency_ms": avg_latency_ms,
            "p95_response_latency_ms": p95_latency_ms,
            "voice_sessions": len(sessions),
            "interruptions_handled": interruptions,
            "corrections_handled": corrections,
            "paid_revenue_inr": paid_revenue,
            "claim_value_inr": claim_value,
            "parts_consumed": parts_consumed,
            "estimated_hours_saved": total_hours_saved,
            "time_saved_assumption_note": f"Illustrative assumption: {manual_sec}s manual vs {voice_sec}s voice baseline.",
            "cost_per_job_inr": avg_cost_per_job,
            "cost_assumption_note": "Illustrative assumption / token-based estimate when sessions logged.",
        },
        "charts": {
            "jobs_per_day": [{"date": d, "count": by_day[d]} for d in sorted(by_day.keys())],
            "jobs_per_engineer": [{"name": k, "count": v} for k, v in by_engineer.most_common()],
            "billing_split": [{"name": k, "value": v} for k, v in by_billing.items()],
            "top_parts": [{"name": k, "qty": v} for k, v in top_parts_counter.most_common(6)],
            "issues_caught": [{"type": k, "count": v} for k, v in issues_caught_counter.items()],
        },
    }


@router.get("/jobs.csv")
def export_jobs_csv(
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("manager", "admin")),
):
    jobs = db.scalars(select(Job).order_by(Job.started_at.desc())).all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "job_number", "status", "engineer", "customer", "serial_number",
        "warranty_decision", "billing_type", "parts_total", "labour_charge",
        "discount_pct", "total_amount", "claim_ready", "errors_caught", "started_at", "closed_at",
    ])
    for j in jobs:
        writer.writerow([
            j.job_number,
            j.status,
            j.engineer.name if j.engineer else "",
            j.customer.name if j.customer else "",
            j.asset.serial_number if j.asset else "",
            j.warranty_decision or "",
            j.billing_type or "",
            j.parts_total,
            j.labour_charge,
            j.discount_pct,
            j.total_amount,
            j.claim_ready,
            j.errors_caught_count,
            j.started_at.isoformat(),
            j.closed_at.isoformat() if j.closed_at else "",
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=jobsaathi_jobs.csv"},
    )


@router.get("/engineers")
def engineer_reports(
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("manager", "admin")),
) -> list[dict[str, Any]]:
    engineers = db.scalars(select(User).where(User.role == "engineer").order_by(User.name.asc())).all()
    today = date.today()
    month_start = today.replace(day=1)
    out: list[dict[str, Any]] = []
    for eng in engineers:
        jobs = db.scalars(select(Job).where(Job.engineer_id == eng.id)).all()
        today_closed = sum(
            1
            for j in jobs
            if j.status in {"closed", "closed_pending_approval"}
            and _aware(j.started_at).date() == today
        )
        month_closed = sum(
            1
            for j in jobs
            if j.status in {"closed", "closed_pending_approval"}
            and _aware(j.started_at).date() >= month_start
        )
        claim_ready = sum(1 for j in jobs if j.claim_ready and j.status in {"closed", "closed_pending_approval"})
        total_closed = sum(1 for j in jobs if j.status in {"closed", "closed_pending_approval"})
        out.append(
            {
                "id": eng.id,
                "name": eng.name,
                "phone": eng.phone,
                "preferred_language": eng.preferred_language,
                "today_closed": today_closed,
                "month_closed": month_closed,
                "total_closed": total_closed,
                "claim_ready_pct": round((claim_ready / total_closed) * 100.0, 1) if total_closed else 0.0,
                "revenue_recorded": round(sum(j.total_amount for j in jobs if j.billing_type == "paid"), 2),
            }
        )
    return out


@router.post("/daily-summary")
def create_daily_summary(
    payload: SummaryGenRequest,
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("manager", "admin")),
) -> dict[str, Any]:
    row = generate_daily_summary(db, target_date=payload.target_date, engineer_id=payload.engineer_id)
    return {
        "id": row.id,
        "date": row.date.isoformat(),
        "scope": row.scope,
        "engineer_id": row.engineer_id,
        "text": row.text,
        "metrics": row.metrics,
        "created_at": row.created_at.isoformat(),
    }


@router.get("/daily-summaries")
def list_daily_summaries(
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("manager", "admin")),
) -> list[dict[str, Any]]:
    rows = db.scalars(select(DailySummary).order_by(DailySummary.date.desc(), DailySummary.id.desc()).limit(30)).all()
    return [
        {
            "id": r.id,
            "date": r.date.isoformat(),
            "scope": r.scope,
            "engineer_id": r.engineer_id,
            "text": r.text,
            "metrics": r.metrics,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]

