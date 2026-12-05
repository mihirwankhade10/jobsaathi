# Gemini Enterprise & ADK Mapping (`GEMINI_ENTERPRISE.md`)

This document explains how JobSaathi's architecture maps onto Google Cloud's **Gemini Enterprise**, **Agent Development Kit (ADK)**, and **Agent Search (Vertex AI Search)** concepts.

---

## 1. Enterprise Knowledge Layer (`KnowledgeProvider`)
- **Interface:** `backend/app/knowledge/provider.py` (`KnowledgeProvider`).
- **Local Implementation (`LocalKnowledgeProvider`):** Chunks uploaded PDF/MD/TXT service manuals, warranty policies, claim rules, and SOPs; embeds them with `gemini-embedding-001` (`settings.gemini_embedding_model`); and ranks snippets via cosine similarity + lexical boost.
- **Enterprise Implementation (`VertexSearchKnowledgeProvider`):** Controlled by `KNOWLEDGE_PROVIDER=vertex_search` and `VERTEX_SEARCH_DATASTORE=projects/<PROJECT>/locations/global/collections/default_collection/dataStores/<DATASTORE_ID>`. Mirrors ADK's `VertexAiSearchTool` pattern so company manuals can live in a governed Vertex AI Search / Gemini Enterprise data store with ACLs and citations without changing agent or tool code.

## 2. Declarative Tool Registry (`live/tools.py`)
Every backend capability (`find_customer`, `get_assets_for_customer`, `find_part`, `check_warranty`, `find_duplicate_job`, `search_knowledge`, `update_job_draft`, `request_document`, `check_stock`, `propose_job_close`, `confirm_job_close`, `request_approval`, `undo_last_action`, `schedule_followup`) is declared once in `TOOL_REGISTRY` with:
- A strict **Pydantic v2 schema** (`args_model`)
- Role-based authorization checks
- Audited execution (`agent_actions` table with latency & structured output)

Because each tool is a pure typed schema + executor, `TOOL_REGISTRY` maps 1:1 to `google.genai.types.FunctionDeclaration` for the Gemini Live API today and can be wrapped directly as ADK `FunctionTool` definitions when deploying inside an ADK multi-agent runtime.

## 3. Live Audio + Deterministic Workflow Separation
- **Gemini Live API (`gemini-live-2.5-flash-native-audio` on Vertex AI):** Handles low-latency Hinglish/Marathi/Tamil/Hindi/English bidirectional speech, barge-in interruptions, and input/output transcription.
- **LangGraph Checkpointed Closing Workflow (`domain/workflow.py`):** Governs transactional state transitions (`collecting` -> `validating` -> `awaiting_documents` -> `proposed` -> `confirmed` -> `executing` -> `awaiting_approval` -> `closed`), ensuring enterprise policy compliance regardless of conversational phrasing.

## 4. Multimodal Vision & Facts-Only Summaries
- **Gemini Flash (`gemini-2.5-flash`):** Extracts structured serial numbers/dates from field photos (`vision/extract.py`) and generates daily manager summaries strictly from verified DB metrics (`domain/summaries.py`).

