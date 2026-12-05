"""LocalKnowledgeProvider: Gemini embeddings + numpy cosine similarity + keyword boost."""

from __future__ import annotations

import logging
from typing import Any

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.knowledge.provider import KnowledgeProvider
from app.models import KnowledgeChunk, KnowledgeDocument
from app.seed import _deterministic_embedding

logger = logging.getLogger(__name__)


def _build_genai_client():
    settings = get_settings()
    if not settings.google_genai_use_vertexai and not settings.gemini_api_key:
        return None
    if settings.google_genai_use_vertexai and not settings.google_cloud_project:
        return None
    from google import genai

    if settings.google_genai_use_vertexai:
        return genai.Client(
            vertexai=True,
            project=settings.google_cloud_project,
            location=settings.google_cloud_location,
        )
    return genai.Client(
        api_key=settings.gemini_api_key,
        http_options={"api_version": "v1beta"},
    )


class LocalKnowledgeProvider(KnowledgeProvider):
    """Default local RAG provider over SQLAlchemy knowledge_chunks."""

    def embed_text(self, text: str) -> list[float]:
        settings = get_settings()
        client = _build_genai_client()
        if client is not None:
            try:
                resp = client.models.embed_content(
                    model=settings.gemini_embedding_model,
                    contents=text,
                )
                if resp.embeddings and resp.embeddings[0].values:
                    return [float(x) for x in resp.embeddings[0].values]
            except Exception as exc:
                logger.warning("Gemini embedding fallback to offline vector: %s", exc)
        return _deterministic_embedding(text)

    def search(self, db: Session, query: str, top_k: int = 4) -> list[dict[str, Any]]:
        rows = db.execute(
            select(KnowledgeChunk, KnowledgeDocument)
            .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
            .where(KnowledgeDocument.status == "indexed")
        ).all()
        if not rows:
            return []

        q_vec = self.embed_text(query)
        q_arr = np.array(q_vec, dtype=np.float32)
        q_norm = float(np.linalg.norm(q_arr)) or 1.0
        q_tokens = {t.strip(".,?!:;\"'()").lower() for t in query.split() if len(t) > 2}

        scored: list[tuple[float, KnowledgeChunk, KnowledgeDocument]] = []
        for chunk, doc in rows:
            c_vec = chunk.embedding or []
            sim = 0.0
            if len(c_vec) == len(q_vec) and len(c_vec) > 0:
                c_arr = np.array(c_vec, dtype=np.float32)
                c_norm = float(np.linalg.norm(c_arr)) or 1.0
                sim = float(np.dot(q_arr, c_arr) / (q_norm * c_norm))

            # Lexical overlap boost ensures Hinglish/exact policy terms rank accurately
            chunk_lower = f"{doc.title} {chunk.text}".lower()
            overlap = sum(1 for tok in q_tokens if tok in chunk_lower)
            lexical_score = min(0.5, overlap * 0.08)
            total_score = round(sim + lexical_score, 4)
            scored.append((total_score, chunk, doc))

        scored.sort(key=lambda item: item[0], reverse=True)
        results: list[dict[str, Any]] = []
        for score, chunk, doc in scored[:top_k]:
            results.append(
                {
                    "chunk_id": chunk.id,
                    "document_id": doc.id,
                    "title": doc.title,
                    "source_type": doc.source_type,
                    "score": score,
                    "text": chunk.text,
                }
            )
        return results

