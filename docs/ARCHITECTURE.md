# JobSaathi Architecture

## Overview
JobSaathi is a real-time, voice-driven field-service workflow agent built for **CoolBreeze Appliances**. It separates **conversational intelligence** (Gemini Live API / Flash) from **deterministic business decisions** (Python rules engine + LangGraph job-closing workflow + SQLAlchemy DB).

## Component Diagram

```
Engineer Mobile PWA (React + Vite + Tailwind + AudioWorklet)
   |-- PCM16 16 kHz mic stream + JSON control frames --WS--> /ws/session (FastAPI)
   |<-- PCM16 24 kHz audio + transcripts + draft + actions --WS-- /ws/session
   |-- Multipart photos (compressed <=1600px JPEG) --HTTPS--> /api/documents --> Gemini Flash Vision
   |
FastAPI Gateway (backend/app/main.py)
   |-- Live Session Proxy (live/session.py) <---> Gemini Live API (Vertex AI / AI Studio)
   |-- Tool Executor (live/tools.py) ----------> Deterministic Rules (domain/rules.py)
   |                                        +--> LangGraph Workflow (domain/workflow.py)
   |                                        +--> Mock ERP Inventory (domain/inventory.py)
   |                                        +--> Mock OEM Claims (domain/claims.py)
   |                                        +--> KnowledgeProvider (knowledge/provider.py)
   |-- Approvals & SSE Bus (domain/approvals.py) ---> Manager Phone / Admin Panel
```

## Key Design Invariants
1. **No LLM in Rules/Money:** Warranty expiry, component warranties, exclusions, duplicate jobs, required documents, discount limits, stock availability, and invoice/claim totals are computed exclusively in `backend/app/domain/rules.py`.
2. **Mandatory Read-Back Before Commit:** `confirm_job_close` rejects any job not in `proposed` status. The agent must invoke `propose_job_close` and obtain spoken or tapped confirmation.
3. **Human-in-the-Loop Approval:** Discounts above engineer limit (10%) or goodwill requests create an `Approval` row, transition the job to `closed_pending_approval`, and pause the LangGraph checkpoint until a manager decides via `/api/approvals/{id}/decision`.
4. **Typed Fallback & Offline Resilience:** Every voice action is mirrored in typed mode (`/ws/session` `text` frame & `POST /api/engineer/agent-turn`) using the exact same tool registry and workflow engine.

