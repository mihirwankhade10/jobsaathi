# Architectural & Technical Decisions (`DECISIONS.md`)

This document records verified Google API specifications, model IDs, and engineering choices for unspecified details in the JobSaathi prototype.

---

## 1. Gemini API & `google-genai` SDK Decisions (Verified against official docs)

- **Unified SDK:** `google-genai` Python SDK (`from google import genai; from google.genai import types`).
  - Note: In `google-genai>=3.7.0`, Developer API (`GEMINI_API_KEY`) defaults `http_options.api_version` to `v1`, which does not expose the `BidiGenerateContent` Live API WebSocket. When `GOOGLE_GENAI_USE_VERTEXAI=false`, the backend explicitly sets `http_options={"api_version": "v1beta"}` so both Gemini Live and preview/latest models connect cleanly.
- **Vertex AI vs Developer API toggle:**
  - Production / Vertex AI: `GOOGLE_GENAI_USE_VERTEXAI=true`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION` (default `us-central1`).
  - Local dev fallback: `GOOGLE_GENAI_USE_VERTEXAI=false` with `GEMINI_API_KEY`.
- **Model IDs (stored in environment variables, never hard-coded):**
  - `GEMINI_LIVE_MODEL`:
    - Vertex AI production: `gemini-live-2.5-flash-native-audio`
    - Gemini Developer API (`GEMINI_API_KEY` fallback): `gemini-3.1-flash-live-preview` (verified ~727 ms first-audio latency vs ~1536 ms on `gemini-2.5-flash-native-audio-preview-12-2025`).
  - `GEMINI_FLASH_MODEL`: `gemini-3.5-flash` (used for serial plate/invoice vision extraction, daily manager summaries, and text-mode simulation/fallback; `gemini-2.5-flash` is deprecated for new API keys).
  - `GEMINI_EMBEDDING_MODEL`: `gemini-embedding-001` (used for local knowledge RAG embeddings).
- **Live API Audio Format:**
  - Client -> Gemini: Raw little-endian 16-bit PCM mono at **16 kHz** (`audio/pcm;rate=16000`) via `session.send_realtime_input(audio=types.Blob(...))`.
  - Gemini -> Client: Raw little-endian 16-bit PCM mono at **24 kHz**.
- **Live API Session Options (`types.LiveConnectConfig`):**
  - `response_modalities=[types.Modality.AUDIO]`
  - `speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=...)))` (configurable from `agent_config`, default `"Kore"` or `"Puck"`).
  - `input_audio_transcription=types.AudioTranscriptionConfig()` and `output_audio_transcription=types.AudioTranscriptionConfig()` for real-time captions and DB transcript logging in Hinglish/Hindi/Marathi/Tamil/English.
  - `context_window_compression=types.ContextWindowCompressionConfig(sliding_window=types.SlidingWindow())` to prevent hitting token limits in longer field calls.
  - `session_resumption=types.SessionResumptionConfig(handle=...)` to support seamless Live API reconnects.
  - Barge-in / automatic VAD is active by default; when `server_content.interrupted` is emitted, the server sends `{type: "interrupted"}` over WebSocket and the browser immediately flushes its AudioWorklet/WebAudio playback queue.

---

## 2. Unspecified Implementation Choices

1. **Password / PIN Hashing:** Use `bcrypt` directly (or `passlib[bcrypt]` pinned cleanly) — we use `bcrypt` via `passlib.hash` or direct `bcrypt.hashpw`/`checkpw` to avoid Python 3.13 + `passlib` deprecation/version mismatch issues. Chose direct `bcrypt` library in `app/auth.py` with cost factor 10 for fast, reliable hashing on Python 3.13.
2. **JWT Strategy:** HS256 JWT signed with `JWT_SECRET`, 12-hour expiry for prototype convenience (configurable via `JWT_EXPIRE_MINUTES`). Engineers log in with phone + 4-digit PIN (or email + password); managers/admins log in with email + password.
3. **Database & Checkpointing:** SQLite (`sqlite:///./jobsaathi.db`) locally with SQLAlchemy 2.0 `create_all` + idempotent `seed.py`. LangGraph `job-closing` workflow uses a custom SQLAlchemy-backed `WorkflowCheckpoint` table (and LangGraph `StateGraph` + `MemorySaver`/SQLite-persisted JSON state) so dropped WebSockets or restarts restore the exact workflow state (`collecting` -> `validating` -> `awaiting_documents` -> `proposed` -> `confirmed` -> `executing` -> `awaiting_approval` -> `closed`/`closed_pending_approval`).
4. **Fuzzy Matching for Hinglish/Indian Names:** Use Python `difflib.SequenceMatcher` + token normalization (stripping honorifics like `ji`, `sahab`, `sir`, `madam`, `bhai`, `mrs`, `mr`) + alias list matching for parts (e.g., `kampressar` -> `Compressor`, `cap` / `kapasitar` -> `Capacitor`).
5. **Warranty & Policy Date Evaluation:** Evaluate `visit_date` deterministically against `asset.warranty_end` (inclusive: `visit_date <= warranty_end` is in warranty; 1 day past `warranty_end` is `out_of_warranty`). Component warranties (e.g., 60 months compressor vs 12 months product) check `purchase_date + component_warranty_months` if the specific part is a covered component, OR `asset.warranty_end` if explicitly overridden on the asset record. Let's make `check_warranty` check `asset.amc_active` (with `amc_end >= visit_date`), `asset.warranty_end >= visit_date`, and component-level warranty (`purchase_date` + `product.warranty_months_compressor` for compressor parts) while respecting `warranty_exclusions` policies! Specifically for the hero scenario ("Gupta ji"), both `asset.warranty_end` AND component warranty are expired in March so it reliably triggers `out_of_warranty`!
6. **Mocked Integrations:**
   - **ERP / Job Card & Inventory System:** Local SQLite DB (`jobs`, `job_parts`, `parts`, `agent_actions` reorder suggestions) simulates ERP stock deduction and PO reorder suggestions. Clearly badged `[MOCK ERP]` in Admin UI and code.
   - **OEM Warranty Claims & Invoicing:** Local DB status + structured claim/invoice summary JSON (`claims.py`) simulates OEM claim submission & customer billing. Clearly badged `[MOCK CLAIMS]` in Admin UI.
   - **Follow-up Calendar / Notifications:** Stored in `agent_actions` / `followups` table rather than an external Google Calendar / Pub/Sub push. Clearly badged `[MOCK CALENDAR/PUBSUB]`.
7. **Text-Mode Agent Runner (Phase 2 & Simulation Tests):** Built in `app/live/text_agent.py` using standard `google-genai` `client.models.generate_content` (with automatic fallback to a deterministic rule-based simulator ONLY when `GEMINI_API_KEY` / Vertex credentials are absent in offline CI/unit test environments, clearly marked in response metadata). Both live voice and text-mode invoke the exact same `ToolExecutor` and `WorkflowEngine`.
8. **Frontend Styling & Fonts:** Tailwind CSS v3 + `lucide-react` + `recharts`. Load `Inter` + `Noto Sans Devanagari` + `Noto Sans Tamil` via Google Fonts in `index.html` with `font-display: swap` so Hinglish, Devanagari, and Tamil render crisply on mobile.
9. **Local vs Cloud Deployment:** Per user instruction, build and verify everything locally first; provide `docker/Dockerfile` and `.dockerignore` ready for Cloud Run, and defer actual Cloud Run deployment until requested.

