"""Document text extraction, chunking, and embedding ingestion."""

from __future__ import annotations

from pathlib import Path

from pypdf import PdfReader
from sqlalchemy.orm import Session

from app.knowledge.provider import get_knowledge_provider
from app.models import KnowledgeChunk, KnowledgeDocument


def extract_text_from_file(file_path: Path) -> str:
    """Extract UTF-8 text from PDF, Markdown, or TXT files."""
    suffix = file_path.suffix.lower()
    if suffix == ".pdf":
        reader = PdfReader(str(file_path))
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n\n".join(pages).strip()
    return file_path.read_text(encoding="utf-8", errors="ignore").strip()


def chunk_text(text: str, max_chars: int = 750, overlap_chars: int = 120) -> list[str]:
    """Split text into overlapping chunks suitable for RAG retrieval."""
    clean = " ".join(text.split())
    if not clean:
        return []
    if len(clean) <= max_chars:
        return [clean]
    chunks: list[str] = []
    start = 0
    while start < len(clean):
        end = min(len(clean), start + max_chars)
        chunks.append(clean[start:end].strip())
        if end >= len(clean):
            break
        start = max(0, end - overlap_chars)
    return chunks


def ingest_knowledge_document(db: Session, doc: KnowledgeDocument) -> int:
    """Extract, chunk, embed, and save KnowledgeChunk rows for a KnowledgeDocument."""
    provider = get_knowledge_provider()
    raw = extract_text_from_file(Path(doc.file_path))
    chunks = chunk_text(raw)

    # Remove old chunks if re-indexing
    db.query(KnowledgeChunk).filter(KnowledgeChunk.document_id == doc.id).delete()
    for idx, text in enumerate(chunks):
        emb = provider.embed_text(text)
        db.add(
            KnowledgeChunk(
                document_id=doc.id,
                chunk_index=idx,
                text=text,
                embedding=emb,
                meta={"title": doc.title, "source_type": doc.source_type},
            )
        )
    doc.status = "indexed"
    db.flush()
    return len(chunks)

