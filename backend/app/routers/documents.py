"""Document & photo upload with Gemini Flash vision extraction."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.auth import require_roles
from app.config import get_settings
from app.db import get_db
from app.domain.workflow import build_draft_snapshot
from app.models import AgentAction, Job, JobDocument, User
from app.vision.extract import extract_document_data

router = APIRouter(prefix="/api/documents", tags=["documents"])

ALLOWED_DOC_TYPES = {
    "serial_plate_photo",
    "faulty_part_photo",
    "invoice_copy",
    "customer_signoff",
    "other",
}
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".pdf"}


@router.post("", status_code=status.HTTP_201_CREATED)
async def upload_document(
    job_id: int = Form(...),
    doc_type: str = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("engineer", "manager", "admin")),
) -> dict[str, Any]:
    """Upload a field photo/document, run Gemini Flash extraction, and verify serials."""
    if doc_type not in ALLOWED_DOC_TYPES:
        raise HTTPException(status_code=400, detail=f"Invalid doc_type. Allowed: {sorted(ALLOWED_DOC_TYPES)}")

    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if current_user.role == "engineer" and job.engineer_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized for this job")

    orig_name = file.filename or "upload.jpg"
    ext = Path(orig_name).suffix.lower() or ".jpg"
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported file type '{ext}'.")

    settings = get_settings()
    raw_bytes = await file.read()
    if len(raw_bytes) > settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="File exceeds 8 MB limit")
    if len(raw_bytes) == 0:
        raise HTTPException(status_code=400, detail="Empty file")

    upload_dir = Path(settings.upload_dir) / f"job_{job.id}"
    upload_dir.mkdir(parents=True, exist_ok=True)
    safe_name = f"{doc_type}_{uuid.uuid4().hex[:10]}{ext}"
    dest_path = upload_dir / safe_name
    dest_path.write_bytes(raw_bytes)

    expected_serial = job.asset.serial_number if job.asset else ""
    extracted = extract_document_data(dest_path, doc_type, expected_serial=expected_serial)
    confidence = float(extracted.get("confidence", 0.0) or 0.0)

    serial_mismatch = False
    verified = confidence >= 0.7
    if doc_type == "serial_plate_photo":
        read_serial = str(extracted.get("serial_number", "")).strip().upper()
        if not read_serial or confidence < 0.7:
            verified = False
        elif expected_serial and read_serial != expected_serial.strip().upper():
            verified = False
            serial_mismatch = True
            job.errors_caught_count += 1

    doc = JobDocument(
        job_id=job.id,
        doc_type=doc_type,
        file_path=str(dest_path),
        extracted_data={**extracted, "original_filename": orig_name, "serial_mismatch": serial_mismatch},
        verified=verified,
    )
    db.add(doc)
    db.flush()

    snapshot = build_draft_snapshot(db, job)
    job.claim_ready = snapshot["is_complete"]

    db.add(
        AgentAction(
            job_id=job.id,
            session_id=job.voice_session_id,
            actor="engineer",
            action_type="upload_document",
            input={"doc_type": doc_type, "filename": orig_name},
            output={"document_id": doc.id, "verified": verified, "extracted_data": extracted, "serial_mismatch": serial_mismatch},
            status="done" if verified else "error",
            duration_ms=20,
        )
    )
    db.commit()
    db.refresh(doc)

    return {
        "id": doc.id,
        "job_id": doc.job_id,
        "doc_type": doc.doc_type,
        "verified": doc.verified,
        "serial_mismatch": serial_mismatch,
        "extracted_data": doc.extracted_data,
        "uploaded_at": doc.uploaded_at.isoformat(),
        "draft": build_draft_snapshot(db, job),
    }


@router.get("/{document_id}")
def get_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("engineer", "manager", "admin")),
):
    """Download/view an uploaded job document safely."""
    doc = db.get(JobDocument, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    job = db.get(Job, doc.job_id)
    if job and current_user.role == "engineer" and job.engineer_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")

    path = Path(doc.file_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="File missing on disk")
    return FileResponse(path)

