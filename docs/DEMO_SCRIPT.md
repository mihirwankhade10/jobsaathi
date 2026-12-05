# JobSaathi Live Demo Script (`DEMO_SCRIPT.md`)

## Pre-Demo Setup
1. Start the local server (`uvicorn app.main:app --host 0.0.0.0 --port 8000` inside `backend/`) and open two browser windows:
   - **Window A (Mobile 390×844):** Engineer PWA — sign in as **Sameer Khan** (`9876543210` / PIN `1234`).
   - **Window B (Desktop / Phone):** Manager Panel — sign in as **Priya Nair** (`priya@coolbreeze.test` / `manager123`).
2. Keep `backend/seed_data/serial_plate_gupta.png` handy for the camera/photo upload step.

---

## Step-by-Step Walkthrough (Hero Scenario)

1. **Start Voice Session:** Sameer opens `/app`, sees **Rajesh Gupta (Gupta ji)** in Today's Jobs, and taps **"I finished a job"** (or **Close via Voice**).
2. **Hinglish Input & Expired Warranty Caught:** Sameer says (or types in fallback mode):
   > *"Gupta ji ke yahan compressor badla, warranty mein hai."*
   - **Observe:** Action timeline shows `find_customer` -> `find_part` -> `check_warranty` -> `update_job_draft`.
   - **Observe:** Warranty chip turns **amber (`out of warranty`)**, `1 claim error caught on site` banner appears, and Saathi replies: *"Gupta ji ki warranty 2026-03-31 ko khatam ho gayi thi. Kya isse paid job bill karun?"*
3. **Confirm Paid + Spoken Interruption / Correction:** Sameer says: *"Haan paid bill kar do."* Then while Saathi is speaking, Sameer interrupts:
   > *"Nahi nahi, capacitor bhi badla tha."*
   - **Observe:** Playback stops immediately (`interrupted`), Run Capacitor (Rs 350) is added to the live Draft Card, and totals recalculate automatically.
4. **Photo Capture & Vision Readback:** Saathi requests `serial_plate_photo` and `customer_signoff`. Sameer taps **Photo** and uploads `serial_plate_gupta.png` (plus signoff).
   - **Observe:** Gemini Flash extracts `CBAC2020031501` and verifies it against Gupta ji's asset record.
5. **Out-of-Policy Discount (HITL Approval):** Sameer asks: *"15% discount de do."*
   - **Observe:** Saathi explains engineer limit is 10% and calls `request_approval`, creating a pending approval assigned to Priya Nair.
6. **Read-Back & Confirm:** Saathi reads the full job summary back. Sameer says *"Haan confirm"* (or taps **Confirm & Close**).
   - **Observe:** Job closes as `closed_pending_approval`, mock ERP deducts stock (triggering a `reorder_suggestion` on low-stock parts), and creates a mock customer invoice.
7. **Manager Approval & Real-Time Update:** In Window B (`/admin/approvals`), Priya taps **Approve** with a note.
   - **Observe:** Sameer's screen receives the `approval_update` event and the job status transitions to `closed`.
8. **Dashboard & Action Replay:** Open `/admin` Dashboard & `/admin/jobs/:id` to show KPIs, latency badge, errors caught on site, mock stock movement, agent action timeline, and generated Daily Summary.

## Multilingual & Noise Variation
- Switch language in Settings (or speak directly) to **Marathi** (*"Deshmukh ji yancha compressor badalla"*) or **Tamil** to demonstrate code-switched multilingual handling.

