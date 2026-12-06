# JobSaathi — Real-Time Voice Agent for Field Service Engineers

**JobSaathi** is a mobile-first PWA and real-time voice workflow agent built for **CoolBreeze Appliances** (Problem Statement 02: *Voice-Driven Agentic Workflow Automation*). Field engineers talk to JobSaathi in Hinglish, Hindi, Marathi, Tamil, or English right after completing a repair; deterministic Python rules validate warranty, spare parts, duplicates, required proof photos, and discount limits, read the summary back aloud, and execute transactional job closure with human-in-the-loop manager approval.

---

## 1. Architecture Summary

- **Frontend (`frontend/`):** React 18 + TypeScript + Vite + Tailwind CSS + TanStack Query + Recharts.
  - **Engineer PWA (`/app/*`):** Mobile-first (360–430 px), AudioWorklet 16 kHz PCM16 capture + 24 kHz PCM16 playback with instant barge-in flush, typed fallback, camera photo upload with client-side compression, Wake Lock, PWA manifest & static-only service worker.
  - **Admin & Manager Panel (`/admin/*`):** Lazy-loaded dashboard, jobs & action replay, approvals queue, CRUD for users/customers/assets/parts/policies, knowledge base RAG + test search, versioned agent config, reports, CSV export, daily summaries, and audit log.
- **Backend (`backend/`):** Python 3.11+ / FastAPI / SQLAlchemy 2.0 / LangGraph / `google-genai` SDK.
  - **Voice Loop (`/ws/session`):** Streams audio directly between browser and **Gemini Live API** (`gemini-live-2.5-flash-native-audio` on Vertex AI or `gemini-2.5-flash-native-audio-preview-12-2025` via `GEMINI_API_KEY`).
  - **Deterministic Rules & Workflow (`domain/rules.py`, `domain/workflow.py`):** Warranty dates/exclusions, duplicate checks, document requirements, discount limits, stock checks, totals, and LangGraph checkpointed closing workflow (`proposed` read-back is enforced in code before commit).
  - **Vision & Summaries (`vision/extract.py`, `domain/summaries.py`):** Gemini Flash (`gemini-2.5-flash`).
  - **Knowledge (`knowledge/`):** `KnowledgeProvider` interface with `LocalKnowledgeProvider` (`gemini-embedding-001` + numpy cosine similarity) and `VertexSearchKnowledgeProvider` stub.

---

## 2. Requirements & Local Setup

- **Python:** 3.11+ (verified on Python 3.13.12)
- **Node.js:** 20+ / 22+ (verified on Node v22.17.1, npm 10.9.2)

### Step 1: Environment Variables
Copy `.env.example` to `.env`:
```bash
cp .env.example .env
```

**Using Google AI Studio API Key (Local Dev Fallback):**
```env
GOOGLE_GENAI_USE_VERTEXAI=false
GEMINI_API_KEY=your-gemini-api-key
GEMINI_LIVE_MODEL=gemini-3.1-flash-live-preview
GEMINI_FLASH_MODEL=gemini-3.5-flash
GEMINI_EMBEDDING_MODEL=gemini-embedding-001
```

**Using Vertex AI (Production / Google Cloud):**
```env
GOOGLE_GENAI_USE_VERTEXAI=true
GOOGLE_CLOUD_PROJECT=your-gcp-project-id
GOOGLE_CLOUD_LOCATION=us-central1
GEMINI_LIVE_MODEL=gemini-live-2.5-flash-native-audio
GEMINI_FLASH_MODEL=gemini-2.5-flash
GEMINI_EMBEDDING_MODEL=gemini-embedding-001
```
*(Note: If neither `GEMINI_API_KEY` nor `GOOGLE_CLOUD_PROJECT` is set, the app runs locally in **typed fallback + offline vision/embedding mode** so every deterministic rule, workflow, upload, and admin feature still works end-to-end.)*

### Step 2: Backend Install, Seed & Run
```bash
python -m venv backend/.venv
# Windows PowerShell:
.\backend\.venv\Scripts\pip.exe install -r backend\requirements.txt
# macOS/Linux: source backend/.venv/bin/activate && pip install -r backend/requirements.txt

# Seed database (idempotent, also runs automatically on FastAPI startup)
cd backend
.\.venv\Scripts\python.exe -m app.seed

# Start FastAPI backend (serves API, WebSocket, and built frontend/dist on port 8000)
.\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000 --reload
```

### Step 3: Frontend Build / Dev Mode
```bash
cd frontend
npm install
npm run build        # Builds frontend/dist served directly by FastAPI at http://localhost:8000
# OR for hot-reload frontend dev server on http://localhost:5173 (proxies /api & /ws to :8000):
npm run dev
```

---

## 3. Demo Logins (when `DEMO_MODE=true`)

| Role | Name | Identifier | PIN / Password |
|---|---|---|---|
| **Engineer** (Hinglish) | Sameer Khan | `9876543210` | `1234` |
| **Engineer** (Marathi) | Ravi Patil | `9876543211` | `1234` |
| **Engineer** (Tamil) | Imran Shaikh | `9876543212` | `1234` |
| **Manager** | Priya Nair | `priya@coolbreeze.test` | `manager123` |
| **Admin** | Aarav Mehta | `admin@coolbreeze.test` | `admin123` |

Sample serial-plate images for testing photo upload are pre-generated at:
- `backend/seed_data/serial_plate_gupta.png` (`CBAC2020031501`)
- `backend/seed_data/serial_plate_deshmukh.png` (`CBAC2024081002`)

---

## 4. Running Tests & Checks

```bash
# Run all checks (ruff, pytest, vitest, tsc, vite build)
bash scripts/check.sh
```
Or individually:
```bash
.\backend\.venv\Scripts\ruff.exe check backend\app
.\backend\.venv\Scripts\pytest.exe backend\tests -v
cd frontend && npm test && npm run build
```

---

## 5. Cloud Run Deployment Steps (Single-Container Option A)

1. Ensure billing is enabled on your GCP project, authenticate `gcloud`, and enable APIs:
   ```bash
   gcloud auth login
   gcloud config set project YOUR_PROJECT_ID
   gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com aiplatform.googleapis.com
   ```
2. Build and deploy directly from the repo root (uses root `Dockerfile` and `.dockerignore`):
   ```bash
   gcloud run deploy jobsaathi \
     --source . \
     --platform managed \
     --region us-central1 \
     --allow-unauthenticated \
     --timeout 900 \
     --min-instances 1 \
     --max-instances 1 \
     --session-affinity \
     --set-env-vars "APP_ENV=production,DEMO_MODE=true,JWT_SECRET=REPLACE_WITH_32_CHAR_RANDOM_SECRET,GOOGLE_GENAI_USE_VERTEXAI=false,GEMINI_API_KEY=YOUR_GEMINI_API_KEY,GEMINI_LIVE_MODEL=gemini-3.1-flash-live-preview,GEMINI_FLASH_MODEL=gemini-3.5-flash,GEMINI_EMBEDDING_MODEL=gemini-embedding-001"
   ```
   *(To use Vertex AI instead of `GEMINI_API_KEY`, set `GOOGLE_GENAI_USE_VERTEXAI=true,GOOGLE_CLOUD_PROJECT=YOUR_PROJECT_ID,GOOGLE_CLOUD_LOCATION=us-central1,GEMINI_LIVE_MODEL=gemini-live-2.5-flash-native-audio`, omit `GEMINI_API_KEY`, and grant the Cloud Run service account the `Vertex AI User` IAM role.)*

---

## 6. What Is Mocked in This Prototype

1. **ERP Inventory & Purchase Orders (`domain/inventory.py`):** Stock deductions and low-stock `reorder_suggestion` records update local SQLite/Postgres tables and are badged `[MOCK ERP]` in the Admin UI rather than calling an external SAP/ERP API.
2. **OEM Warranty Claims & Customer Billing (`domain/claims.py`):** Raises structured claim/invoice action records (`CLM-...` / `INV-...`) in the local database rather than submitting to an external OEM claims portal.
3. **Follow-up Calendar & Pub/Sub (`live/tools.py`, `domain/approvals.py`):** Follow-up entries log to `agent_actions` (`schedule_followup`) and real-time approval notifications use an in-process async event bus + SSE/WebSocket push rather than Google Calendar / Cloud Pub/Sub.
4. **Vertex AI Search (`knowledge/vertex_provider.py`):** Implemented as an adapter stub that falls back to `LocalKnowledgeProvider` until `VERTEX_SEARCH_DATASTORE` and `KNOWLEDGE_PROVIDER=vertex_search` are provisioned.
5. **Offline Fallback Mode:** When no `GEMINI_API_KEY` or Vertex AI project is configured, `text_agent.py`, `vision/extract.py`, and `local_provider.py` run deterministic local fallbacks (and `test_live_api_wav_smoke` skips) so offline tests and demos still operate reliably.

