"""KnowledgeProvider abstraction for company manuals, policies, and claim rules."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from sqlalchemy.orm import Session


class KnowledgeProvider(ABC):
    """Interface allowing local RAG and Vertex AI Search / Gemini Enterprise to swap cleanly."""

    @abstractmethod
    def search(self, db: Session, query: str, top_k: int = 4) -> list[dict[str, Any]]:
        """Return top_k matching snippets with document title, source_type, chunk_id, score, text."""

    @abstractmethod
    def embed_text(self, text: str) -> list[float]:
        """Compute embedding vector for a text chunk or query."""

