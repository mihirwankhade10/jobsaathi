"""Latency and voice session metrics endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import require_roles
from app.db import get_db
from app.models import User, VoiceSession

router = APIRouter(prefix="/api/metrics", tags=["metrics"])


class LatencySample(BaseModel):
    session_id: int
    ms: float = Field(..., gt=0)


@router.post("/latency")
def record_latency(
    payload: LatencySample,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("engineer", "manager", "admin")),
) -> dict[str, Any]:
    vs = db.get(VoiceSession, payload.session_id)
    if not vs:
        raise HTTPException(status_code=404, detail="Voice session not found")
    if current_user.role == "engineer" and vs.engineer_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")
    vs.avg_response_latency_ms = (
        round(payload.ms, 1)
        if vs.avg_response_latency_ms <= 0
        else round((vs.avg_response_latency_ms + payload.ms) / 2.0, 1)
    )
    vs.p95_latency_ms = max(vs.p95_latency_ms, round(payload.ms, 1))
    db.commit()
    return {"session_id": vs.id, "avg_response_latency_ms": vs.avg_response_latency_ms, "p95_latency_ms": vs.p95_latency_ms}


@router.get("/sessions")
def list_voice_sessions(
    limit: int = 50,
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("manager", "admin")),
) -> list[dict[str, Any]]:
    rows = db.scalars(select(VoiceSession).order_by(VoiceSession.started_at.desc()).limit(limit)).all()
    return [
        {
            "id": s.id,
            "engineer_id": s.engineer_id,
            "engineer_name": s.engineer.name if s.engineer else "",
            "job_id": s.job_id,
            "language_detected": s.language_detected,
            "started_at": s.started_at.isoformat(),
            "ended_at": s.ended_at.isoformat() if s.ended_at else None,
            "turns": s.turns,
            "interruptions_count": s.interruptions_count,
            "corrections_count": s.corrections_count,
            "avg_response_latency_ms": s.avg_response_latency_ms,
            "p95_latency_ms": s.p95_latency_ms,
            "token_count": s.token_count,
            "estimated_cost_inr": s.estimated_cost_inr,
        }
        for s in rows
    ]

