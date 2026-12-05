# JobSaathi Test Report (`TEST_REPORT.md`)

**Verification Date:** 2026-12-05  
**Environment:** Windows 11, Python 3.13.12, Node v22.17.1, Offline Local Prototype (no `GEMINI_API_KEY` or `GOOGLE_CLOUD_PROJECT` configured in local environment).

---

## 1. Automated Test Summary

| Suite | Command | Result | Scope & Notes |
|---|---|---|---|
| **Backend Unit, Rules, Tools, API & Simulation Tests** | `.\backend\.venv\Scripts\pytest.exe backend\tests -v` | **56 passed, 1 skipped** | All rules (`test_rules.py`: 28 tests), auth/seed (`test_auth_and_seed.py`: 4 tests), tools/workflow/permissions (`test_tools_and_workflow.py`: 6 tests), 10 scripted agent simulations (`test_agent_simulations.py`: 10 tests), admin/knowledge/reports (`test_admin_and_knowledge.py`: 4 tests), and WebSocket protocol tests (`test_live_ws.py`: 2 passed, 1 skipped). |
| **Live Gemini Audio WAV Smoke Test** | `test_live_api_wav_smoke` | **Skipped (by design)** | Requires `GEMINI_API_KEY` or `GOOGLE_CLOUD_PROJECT`. WAV fixtures (`16 kHz PCM16 mono` clean, noisy, barge-in) are generated in `backend/tests/audio/`. |
| **Backend Lint** | `.\backend\.venv\Scripts\ruff.exe check backend\app` | **Passed (0 errors)** | Verified after final edit. |
| **Frontend Component Tests** | `cd frontend && npm test` | **2 passed** | `tests/EngineerComponents.test.tsx` (`DraftCard`, `StatusChip`). |
| **Frontend TypeCheck & Production Build** | `cd frontend && npm run build` | **Passed** | `tsc -b` + `vite build`. Main Engineer bundle: `84.38 kB` gzipped (`< 250 kB` target). Lazy-loaded Admin Dashboard chunk: `116.27 kB` gzipped. |
| **Live FastAPI + SPA + WebSocket Smoke Check** | Live `uvicorn app.main:app` on port `8010` | **Passed** | Verified `/healthz`, `/app`, `/admin`, `/manifest.webmanifest`, `/sw.js`, `/icons/icon-192.png`, `/api/auth/login`, and `/ws/session` round-trip (`224.8 ms` in offline deterministic mode). |
| **Playwright Mobile E2E** | `npx --no-install playwright --version` | **Not run (Playwright not installed)** | Playwright is not installed in the local workspace. |

---

## 2. Non-Functional Measurements

- **Local WebSocket Fallback Turn Latency:** `224.8 ms` round-trip over local Uvicorn WebSocket (`118.3 ms` in-process text-turn). Real Gemini Live API audio latency must be measured once `GEMINI_API_KEY` or Vertex AI credentials are supplied.
- **Cost Per Job (Illustrative Assumption):** Baseline assumption configured in `SystemSettings` is `Rs 3.00 / job`; live token-based estimate (`VoiceSession.estimated_cost_inr`) populates automatically from Gemini `usage_metadata` during live sessions.
- **Time to Complete Hero Scenario:** Manual baseline assumption `420 s` (7 min) vs voice baseline assumption `65 s` (clearly labelled **"illustrative assumption"** in Dashboard and Settings).

---

## 3. Manual Mobile & Live Voice Checklist (To Tick on Real Devices Over HTTPS)

- [ ] Installs as standalone PWA on Android Chrome & iOS Safari 16+
- [ ] Microphone permission pre-prompt explains usage; denied state falls back cleanly to typed mode
- [ ] 24 kHz agent audio output audible via speakerphone / earpiece with echo cancellation active
- [ ] Spoken barge-in interruption flushes browser playback queue within ~300 ms
- [ ] Phone call / tab-switch interruption pauses audio cleanly and offers "Tap to Resume"
- [ ] Airplane-mode toggle displays "Weak connection — reconnecting" banner and restores draft on reconnect
- [ ] Camera capture (`capture="environment"`) compresses photo and extracts serial via Gemini Flash
- [ ] Layout verified on 360×640, 390×844, 430×932, landscape orientation, and Dark Mode

---

## 4. Known Limitations

1. Live Gemini audio-to-audio (`gemini-live-2.5-flash-native-audio` / `gemini-2.5-flash-native-audio-preview-12-2025`), Gemini Flash Vision extraction, and `gemini-embedding-001` embeddings were verified via SDK schema/type inspection and offline fallback paths; live cloud calls require populating `.env` with `GEMINI_API_KEY` or Vertex AI project credentials.
2. ERP stock deduction, OEM warranty claims, customer invoicing, calendar follow-ups, and Pub/Sub approval notifications are mocked in local SQLite/in-memory bus and clearly badged `[MOCK]` in the UI.
3. Cloud Run deployment was intentionally deferred per user instruction.

