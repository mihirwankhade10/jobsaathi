"""VertexSearchKnowledgeProvider stub for Vertex AI Search / Gemini Enterprise."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from app.config import get_settings
from app.knowledge.local_provider import LocalKnowledgeProvider
from app.knowledge.provider import KnowledgeProvider

logger = logging.getLogger(__name__)


class VertexSearchKnowledgeProvider(KnowledgeProvider):
    """Adapter for Google Cloud Vertex AI Search / Gemini Enterprise Data Store.

    TODO(enterprise): Wire google-cloud-discoveryengine SearchServiceClient.search()
    against settings.vertex_search_datastore when deployed with a provisioned
    Gemini Enterprise / Vertex AI Search data store. Falls back to LocalKnowledgeProvider
    when VERTEX_SEARCH_DATASTORE is unset.
    """

    def __init__(self) -> None:
        self._fallback = LocalKnowledgeProvider()
        self.datastore = get_settings().vertex_search_datastore

    def embed_text(self, text: str) -> list[float]:
        return self._fallback.embed_text(text)

    def search(self, db: Session, query: str, top_k: int = 4) -> list[dict[str, Any]]:
        if not self.datastore:
            logger.info("VERTEX_SEARCH_DATASTORE unset; falling back to LocalKnowledgeProvider")
            return self._fallback.search(db, query, top_k=top_k)

        # TODO: Replace with discoveryengine_v1.SearchServiceClient call against self.datastore
        logger.warning(
            "VertexSearchKnowledgeProvider stub invoked for datastore=%s; returning local search results",
            self.datastore,
        )
        results = self._fallback.search(db, query, top_k=top_k)
        for item in results:
            item["provider"] = "vertex_search_stub"
        return results

