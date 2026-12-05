"""Knowledge base upload, listing, deletion, test search, and re-index endpoints."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import require_roles
from app.config import get_settings
from app.db import get_db
from app.knowledge.ingest import ingest_knowledge_document
from app.knowledge.provider import get_knowledge_provider
from app.models import KnowledgeChunk, KnowledgeDocument, User

router = APIRouter(prefix="/api/knowledge", tags=["knowledge"])

ALLOWED_KB_EXT = {".md", ".txt", ".pdf"}
ALLOWED_SOURCE_TYPES = {"manual", "warranty_policy", "claim_rules", "sop", "catalogue"}


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(..., min_length=2)
    top_k: int = Field(default=4, ge=1, le=10)


@router.get("")
def list_knowledge_docs(
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("manager", "admin")),
) -> list[dict[str, Any]]:
    docs = db.scalars(select(KnowledgeDocument).order_by(KnowledgeDocument.id.desc())).all()
    out: list[dict[str, Any]] = []
    for d in docs:
        chunk_count = db.query(KnowledgeChunk).filter(KnowledgeChunk.document_id == d.id).count()
        out.append(
            {
                "id": d.id,
                "title": d.title,
                "source_type": d.source_type,
                "status": d.status,
                "chunk_count": chunk_count,
                "created_at": d.created_at.isoformat(),
            }
        )
    return out


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_knowledge_doc(
    title: str = Form(...),
    source_type: str = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    admin_user: User = Depends(require_roles("admin")),
) -> dict[str, Any]:
    if source_type not in ALLOWED_SOURCE_TYPES:
        raise HTTPException(status_code=400, detail=f"Invalid source_type. Allowed: {sorted(ALLOWED_SOURCE_TYPES)}")
    orig = file.filename or "doc.txt"
    ext = Path(orig).suffix.lower()
    if ext not in ALLOWED_KB_EXT:
        raise HTTPException(status_code=400, detail=f"Supported formats: {sorted(ALLOWED_KB_EXT)}")

    settings = get_settings()
    kb_dir = Path(settings.upload_dir) / "knowledge"
    kb_dir.mkdir(parents=True, exist_ok=True)
    dest = kb_dir / f"{uuid.uuid4().hex[:10]}_{Path(orig).name}"
    dest.write_bytes(await file.read())

    doc = KnowledgeDocument(
        title=title.strip(),
        source_type=source_type,
        file_path=str(dest),
        status="indexing",
        uploaded_by=admin_user.id,
    )
    db.add(doc)
    db.flush()
    num_chunks = ingest_knowledge_document(db, doc)
    db.commit()
    return {"id": doc.id, "title": doc.title, "source_type": doc.source_type, "chunks": num_chunks, "status": doc.status}


@router.delete("/{doc_id}")
def delete_knowledge_doc(
    doc_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("admin")),
) -> dict[str, Any]:
    doc = db.get(KnowledgeDocument, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Knowledge document not found")
    db.delete(doc)
    db.commit()
    return {"deleted": True, "id": doc_id}


@router.post("/search")
def test_knowledge_search(
    payload: KnowledgeSearchRequest,
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("manager", "admin")),
) -> dict[str, Any]:
    provider = get_knowledge_provider()
    hits = provider.search(db, payload.query, top_k=payload.top_k)
    return {"query": payload.query, "provider": get_settings().knowledge_provider, "hits": hits}


@router.post("/reindex")
def reindex_all_knowledge(
    db: Session = Depends(get_db),
    _user: User = Depends(require_roles("admin")),
) -> dict[str, Any]:
    docs = db.scalars(select(KnowledgeDocument)).all()
    total_chunks = 0
    for d in docs:
        if Path(d.file_path).exists():
            total_chunks += ingest_knowledge_document(db, d)
    db.commit()
    return {"documents_reindexed": len(docs), "total_chunks": total_chunks}

