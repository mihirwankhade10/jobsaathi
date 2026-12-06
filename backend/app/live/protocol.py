"""WebSocket protocol types between browser PWA and FastAPI gateway."""

from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel


class ClientStartMessage(BaseModel):
    type: Literal["start"]
    language_hint: Optional[str] = None
    job_id: Optional[int] = None
    customer_id: Optional[int] = None


class ClientTextMessage(BaseModel):
    type: Literal["text"]
    text: str


class ClientConfirmDraftMessage(BaseModel):
    type: Literal["confirm_draft"]
    draft_id: int


class ClientCancelDraftMessage(BaseModel):
    type: Literal["cancel_draft"]
    draft_id: int


class ClientUndoMessage(BaseModel):
    type: Literal["undo"]


class ClientDocumentUploadedMessage(BaseModel):
    type: Literal["document_uploaded"]
    document_id: int


class ClientLatencyMessage(BaseModel):
    type: Literal["client_latency"]
    ms: float


class ClientEndMessage(BaseModel):
    type: Literal["end"]


def server_transcript(speaker: str, text: str, final: bool = True) -> dict[str, Any]:
    return {"type": "transcript", "speaker": speaker, "text": text, "final": final}


def server_interrupted() -> dict[str, Any]:
    return {"type": "interrupted"}


def server_action(
    name: str,
    status: Literal["running", "done", "error"],
    summary: str,
    duration_ms: int = 0,
) -> dict[str, Any]:
    return {
        "type": "action",
        "name": name,
        "status": status,
        "summary": summary,
        "duration_ms": duration_ms,
    }


def server_draft(draft: dict[str, Any]) -> dict[str, Any]:
    return {"type": "draft", "draft": draft}


def server_request_document(doc_type: str, reason: str) -> dict[str, Any]:
    return {"type": "request_document", "doc_type": doc_type, "reason": reason}


def server_approval_update(status: str, note: str = "", job_id: Optional[int] = None) -> dict[str, Any]:
    return {"type": "approval_update", "status": status, "note": note, "job_id": job_id}


def server_state(
    value: Literal["listening", "thinking", "speaking", "waiting_approval", "idle"]
) -> dict[str, Any]:
    return {"type": "state", "value": value}


def server_agent_profile(persona_name: str, voice_name: str) -> dict[str, Any]:
    return {"type": "agent_profile", "persona_name": persona_name, "voice_name": voice_name}


def server_error(message: str) -> dict[str, Any]:
    return {"type": "error", "message": message}
