"""Real-time Gemini Live API WebSocket session handler."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import WebSocket, WebSocketDisconnect
from google import genai
from google.genai import types
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import decode_token
from app.config import get_settings
from app.db import SessionLocal
from app.domain.approvals import approval_bus
from app.domain.workflow import build_draft_snapshot, confirm_job_close, undo_last_commit
from app.live.protocol import (
    server_action,
    server_agent_profile,
    server_approval_update,
    server_draft,
    server_error,
    server_interrupted,
    server_request_document,
    server_state,
    server_transcript,
)
from app.live.system_prompt import build_system_instruction
from app.live.text_agent import run_text_agent_turn
from app.live.tools import SessionContext, build_gemini_tools, execute_tool
from app.models import (
    AgentConfig,
    Customer,
    Job,
    JobDocument,
    Transcript,
    User,
    VoiceSession,
)

logger = logging.getLogger(__name__)
_CTRL_TOKEN_RE = re.compile(r"<ctrl\d+>")


def _clean_transcript(text: str) -> str:
    return _CTRL_TOKEN_RE.sub("", text or "")


def _create_live_client() -> Optional[genai.Client]:
    settings = get_settings()
    if settings.google_genai_use_vertexai:
        if not settings.google_cloud_project:
            return None
        return genai.Client(
            vertexai=True,
            project=settings.google_cloud_project,
            location=settings.google_cloud_location,
        )
    if settings.gemini_api_key:
        # Gemini Live API (BidiGenerateContent) requires v1beta on the Developer API
        return genai.Client(
            api_key=settings.gemini_api_key,
            http_options={"api_version": "v1beta"},
        )
    return None


def _percentile_95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(0.95 * (len(ordered) - 1))))
    return round(ordered[idx], 1)


async def handle_voice_websocket(
    ws: WebSocket,
    token: Optional[str],
    job_id: Optional[int] = None,
    customer_id: Optional[int] = None,
    language_hint: Optional[str] = None,
) -> None:
    """Manage one WebSocket connection <-> Gemini Live session (with typed fallback)."""
    if not token:
        await ws.close(code=4401, reason="Missing authentication token")
        return

    try:
        payload = decode_token(token)
        user_id = int(payload["sub"])
    except Exception:
        await ws.close(code=4401, reason="Invalid token")
        return

    settings = get_settings()
    db: Session = SessionLocal()
    engineer: Optional[User] = None
    voice_session: Optional[VoiceSession] = None

    try:
        engineer = db.get(User, user_id)
        if not engineer or not engineer.active:
            await ws.close(code=4401, reason="Inactive user")
            return

        # Rate-limit sessions per hour (in demo_mode, ignore 0-turn page reloads/reconnects)
        one_hour_ago = datetime.now(timezone.utc) - timedelta(hours=1)
        rate_stmt = select(VoiceSession).where(
            VoiceSession.engineer_id == engineer.id,
            VoiceSession.started_at >= one_hour_ago,
        )
        if settings.demo_mode:
            rate_stmt = rate_stmt.where(VoiceSession.turns > 0)
        recent_sessions = db.scalars(rate_stmt).all()
        if len(recent_sessions) >= settings.max_sessions_per_user_per_hour:
            await ws.accept()
            await ws.send_json(server_error("Hourly voice session limit reached. Please try again later."))
            await ws.close(code=4429)
            return

        # Validate job ownership if job_id given
        active_job: Optional[Job] = None
        if job_id:
            active_job = db.get(Job, job_id)
            if not active_job or (engineer.role == "engineer" and active_job.engineer_id != engineer.id):
                await ws.accept()
                await ws.send_json(server_error("Requested job not found or unauthorized."))
                await ws.close(code=4403)
                return

        await ws.accept()

        voice_session = VoiceSession(
            engineer_id=engineer.id,
            job_id=active_job.id if active_job else None,
            language_detected=language_hint or engineer.preferred_language,
        )
        db.add(voice_session)
        db.commit()
        db.refresh(voice_session)

        ctx = SessionContext(
            engineer=engineer,
            session_id=voice_session.id,
            job_id=active_job.id if active_job else None,
            customer_id=active_job.customer_id if active_job else customer_id,
            asset_id=active_job.asset_id if active_job else None,
            language=language_hint or engineer.preferred_language,
        )
        if active_job:
            active_job.voice_session_id = voice_session.id
            db.commit()
            await ws.send_json(server_draft(build_draft_snapshot(db, active_job)))

        latencies_ms: list[float] = []
        last_input_ts: Optional[float] = None
        first_chunk_recorded = False
        resumption_handle: Optional[str] = None
        greeted = False
        pending_greet = False
        live_client = _create_live_client()
        cfg_init = db.scalar(select(AgentConfig).order_by(AgentConfig.version.desc()).limit(1))
        live_session_ref: dict[str, Any] = {
            "session": None,
            "persona_name": cfg_init.persona_name if cfg_init else "Gayatri",
            "voice_name": cfg_init.voice_name if cfg_init else "Kore",
        }
        stop_event = asyncio.Event()
        ws_lock = asyncio.Lock()

        async def ws_send_json(payload: dict[str, Any]) -> None:
            async with ws_lock:
                await ws.send_json(payload)

        async def ws_send_bytes(data: bytes) -> None:
            async with ws_lock:
                await ws.send_bytes(data)

        async def _flush_pending_events() -> None:
            while ctx.pending_events:
                ev = ctx.pending_events.pop(0)
                if ev["type"] == "draft":
                    await ws_send_json(server_draft(ev["draft"]))
                elif ev["type"] == "request_document":
                    await ws_send_json(server_request_document(ev["doc_type"], ev["reason"]))

        async def _record_latency(ms: float, persist: bool = False) -> None:
            latencies_ms.append(ms)
            voice_session.avg_response_latency_ms = round(sum(latencies_ms) / len(latencies_ms), 1)
            voice_session.p95_latency_ms = _percentile_95(latencies_ms)
            if persist:
                db.commit()

        async def _maybe_send_greeting(live_sess) -> None:
            nonlocal greeted, pending_greet
            if live_sess is None or greeted or not pending_greet:
                return
            greeted = True
            pending_greet = False
            persona_now = live_session_ref.get("persona_name", "Gayatri")
            if ctx.job_id:
                greet_prompt = (
                    f"[SYSTEM EVENT: Engineer {engineer.name} just started voice mode for active job id={ctx.job_id}. "
                    f"Greet {engineer.name} warmly in 1 short sentence as {persona_now} in {ctx.language}, "
                    "and ask what update they have on this job.]"
                )
            else:
                greet_prompt = (
                    f"[SYSTEM EVENT: Engineer {engineer.name} just started voice mode. "
                    f"Greet {engineer.name} warmly in 1 short sentence as {persona_now} in {ctx.language}, "
                    "and ask which customer's job they just finished.]"
                )
            try:
                await live_sess.send_client_content(
                    turns=types.Content(role="user", parts=[types.Part.from_text(text=greet_prompt)]),
                    turn_complete=True,
                )
            except Exception as exc:
                logger.warning("Failed to trigger initial greeting: %s", exc)

        async def _handle_control_json(msg: dict[str, Any]) -> None:
            nonlocal last_input_ts, first_chunk_recorded, pending_greet
            mtype = msg.get("type")

            if mtype == "ping":
                return

            if mtype == "start":
                if msg.get("language_hint"):
                    ctx.language = str(msg["language_hint"])
                    voice_session.language_detected = ctx.language
                if msg.get("job_id"):
                    j = db.get(Job, int(msg["job_id"]))
                    if j and (engineer.role != "engineer" or j.engineer_id == engineer.id):
                        ctx.job_id = j.id
                        ctx.customer_id = j.customer_id
                        ctx.asset_id = j.asset_id
                        voice_session.job_id = j.id
                        j.voice_session_id = voice_session.id
                        await ws_send_json(server_draft(build_draft_snapshot(db, j)))
                elif msg.get("customer_id"):
                    ctx.customer_id = int(msg["customer_id"])
                cfg_now = db.scalar(select(AgentConfig).order_by(AgentConfig.version.desc()).limit(1))
                persona_now = cfg_now.persona_name if cfg_now else "Gayatri"
                voice_now = cfg_now.voice_name if cfg_now else "Kore"
                live_session_ref["persona_name"] = persona_now
                live_session_ref["voice_name"] = voice_now
                db.commit()
                await ws_send_json(server_state("listening"))
                await ws_send_json(server_agent_profile(persona_now, voice_now))

            elif mtype == "mic_ready":
                if not greeted:
                    pending_greet = True
                    await _maybe_send_greeting(live_session_ref.get("session"))

            elif mtype == "text":
                user_text = str(msg.get("text", "")).strip()
                if not user_text:
                    return
                last_input_ts = time.perf_counter()
                first_chunk_recorded = False
                await ws_send_json(server_transcript("engineer", user_text, final=True))
                await ws_send_json(server_state("thinking"))

                live_sess = live_session_ref.get("session")
                if live_sess is not None:
                    db.add(Transcript(session_id=voice_session.id, speaker="engineer", text=user_text))
                    voice_session.turns += 1
                    db.commit()
                    await live_sess.send_client_content(
                        turns=types.Content(role="user", parts=[types.Part.from_text(text=user_text)]),
                        turn_complete=True,
                    )
                else:
                    # Unified fallback through the exact same text-mode agent pipeline
                    turn_res = await asyncio.to_thread(
                        run_text_agent_turn,
                        db,
                        engineer,
                        user_text,
                        ctx.job_id,
                        voice_session.id,
                        ctx.customer_id,
                        ctx.language,
                    )
                    ctx.job_id = turn_res.get("job_id") or ctx.job_id
                    if turn_res.get("draft"):
                        ctx.customer_id = turn_res["draft"].get("customer_id") or ctx.customer_id
                        ctx.asset_id = turn_res["draft"].get("asset_id") or ctx.asset_id
                    for act in turn_res.get("actions", []):
                        await ws_send_json(
                            server_action(
                                act["name"],
                                act["status"],
                                act.get("summary", ""),
                                act.get("duration_ms", 0),
                            )
                        )
                    for ev in turn_res.get("events", []):
                        if ev["type"] == "request_document":
                            await ws_send_json(server_request_document(ev["doc_type"], ev["reason"]))
                    if turn_res.get("draft"):
                        await ws_send_json(server_draft(turn_res["draft"]))
                    await ws_send_json(server_transcript("agent", turn_res["reply"], final=True))
                    await _record_latency(float(turn_res.get("latency_ms", 0.0)))
                    await ws_send_json(server_state("listening"))

            elif mtype == "confirm_draft":
                draft_id = int(msg.get("draft_id") or ctx.job_id or 0)
                if not draft_id:
                    await ws.send_json(server_error("No active draft to confirm."))
                    return
                await ws_send_json(server_action("confirm_job_close", "running", "Closing job card...", 0))
                res = confirm_job_close(db, draft_id, engineer, session_id=voice_session.id)
                if res.get("ok"):
                    await ws_send_json(
                        server_action("confirm_job_close", "done", res.get("status", "closed"), 15)
                    )
                    await ws_send_json(server_draft(res["draft"]))
                    confirm_msg = (
                        f"Job {res['job_number']} confirmed and sent for manager approval."
                        if res["status"] == "closed_pending_approval"
                        else f"Job {res['job_number']} closed, stock updated, and billing/claim recorded."
                    )
                    await ws_send_json(server_transcript("agent", confirm_msg, final=True))
                    if res["status"] == "closed_pending_approval":
                        await ws_send_json(server_state("waiting_approval"))
                else:
                    await ws_send_json(server_action("confirm_job_close", "error", res.get("error", ""), 5))
                    await ws_send_json(server_error(res.get("error", "Cannot confirm draft")))

            elif mtype == "cancel_draft":
                draft_id = int(msg.get("draft_id") or ctx.job_id or 0)
                if draft_id:
                    res = undo_last_commit(db, draft_id, engineer, session_id=voice_session.id, cancel_job=False)
                    if res.get("draft"):
                        await ws_send_json(server_draft(res["draft"]))
                    await ws_send_json(server_transcript("agent", "Proposal cancelled. You can continue editing.", final=True))

            elif mtype == "undo":
                if ctx.job_id:
                    res = undo_last_commit(db, ctx.job_id, engineer, session_id=voice_session.id)
                    if res.get("ok"):
                        await ws_send_json(server_action("undo_last_action", "done", "Restored stock & reopened draft", 5))
                        if res.get("draft"):
                            await ws_send_json(server_draft(res["draft"]))
                        await ws_send_json(server_transcript("agent", "Last commit undone and stock restored.", final=True))
                    else:
                        await ws_send_json(server_error(res.get("error", "Undo failed")))

            elif mtype == "document_uploaded":
                doc_id = int(msg.get("document_id", 0))
                doc = db.get(JobDocument, doc_id)
                if doc and (not ctx.job_id or doc.job_id == ctx.job_id):
                    job_obj = db.get(Job, doc.job_id)
                    if job_obj:
                        await ws_send_json(server_draft(build_draft_snapshot(db, job_obj)))
                    ext = doc.extracted_data or {}
                    note = (
                        f"[SYSTEM EVENT: Engineer uploaded {doc.doc_type}. "
                        f"Extracted data: {json.dumps(ext)}. Verified={doc.verified}. "
                        "Read back what was extracted and ask the engineer to confirm, or ask to retake if mismatch/low confidence.]"
                    )
                    live_sess = live_session_ref.get("session")
                    if live_sess is not None:
                        await live_sess.send_client_content(
                            turns=types.Content(role="user", parts=[types.Part.from_text(text=note)]),
                            turn_complete=True,
                        )
                    else:
                        serial_txt = ext.get("serial_number", "")
                        if doc.doc_type == "serial_plate_photo" and serial_txt:
                            msg_txt = (
                                f"Serial plate photo mila: serial {serial_txt} read hua hai "
                                f"({'verified' if doc.verified else 'mismatch/low confidence, please verify'}). Confirm karein?"
                            )
                        else:
                            msg_txt = f"{doc.doc_type.replace('_', ' ')} upload ho gaya hai."
                        await ws_send_json(server_transcript("agent", msg_txt, final=True))

            elif mtype == "client_latency":
                ms = float(msg.get("ms", 0.0))
                if ms > 0:
                    await _record_latency(ms)

            elif mtype == "end":
                stop_event.set()

        async def _approval_pump() -> None:
            q = approval_bus.subscribe(engineer.id)
            try:
                while not stop_event.is_set():
                    try:
                        ev = await asyncio.wait_for(q.get(), timeout=1.0)
                        await ws_send_json(
                            server_approval_update(ev["status"], ev.get("note", ""), ev.get("job_id"))
                        )
                        if ctx.job_id and ev.get("job_id") == ctx.job_id:
                            job_obj = db.get(Job, ctx.job_id)
                            if job_obj:
                                await ws_send_json(server_draft(build_draft_snapshot(db, job_obj)))
                    except asyncio.TimeoutError:
                        continue
            finally:
                approval_bus.unsubscribe(engineer.id, q)

        async def _browser_pump() -> None:
            nonlocal last_input_ts, first_chunk_recorded
            while not stop_event.is_set():
                try:
                    raw = await asyncio.wait_for(ws.receive(), timeout=float(settings.idle_timeout_seconds))
                except asyncio.TimeoutError:
                    await ws_send_json(server_error("Session idle timeout reached."))
                    stop_event.set()
                    break

                if raw.get("type") == "websocket.disconnect":
                    stop_event.set()
                    break

                if raw.get("bytes") is not None:
                    audio_chunk = raw["bytes"]
                    if not audio_chunk:
                        continue
                    last_input_ts = time.perf_counter()
                    first_chunk_recorded = False
                    live_sess = live_session_ref.get("session")
                    if live_sess is not None:
                        try:
                            await live_sess.send_realtime_input(
                                audio=types.Blob(data=audio_chunk, mime_type="audio/pcm;rate=16000")
                            )
                        except Exception as exc:
                            logger.warning("Gemini live send_realtime_input failed, awaiting reconnect: %s", exc)
                            live_session_ref["session"] = None
                elif raw.get("text") is not None:
                    try:
                        msg = json.loads(raw["text"])
                    except json.JSONDecodeError:
                        await ws_send_json(server_error("Invalid JSON frame"))
                        continue
                    await _handle_control_json(msg)

        async def _gemini_receive_pump(live_sess) -> bool:
            """Pump messages for one live connection; return True to reconnect cleanly if Gemini closed/go_away."""
            nonlocal resumption_handle, first_chunk_recorded
            eng_buf = ""
            agent_buf = ""
            speaking_announced = False
            should_reconnect = False
            while not stop_event.is_set():
                msg_count = 0
                async for message in live_sess.receive():
                    msg_count += 1
                    if stop_event.is_set():
                        break

                    if getattr(message, "session_resumption_update", None):
                        upd = message.session_resumption_update
                        if getattr(upd, "new_handle", None):
                            resumption_handle = upd.new_handle

                    if getattr(message, "go_away", None):
                        logger.info("Gemini Live go_away received; will resume seamlessly.")
                        should_reconnect = True

                    if getattr(message, "usage_metadata", None):
                        usage = message.usage_metadata
                        tok = int(getattr(usage, "total_token_count", 0) or 0)
                        if tok > 0:
                            voice_session.token_count = max(voice_session.token_count, tok)
                            voice_session.estimated_cost_inr = round((voice_session.token_count / 1000.0) * 0.15, 3)

                    if getattr(message, "tool_call_cancellation", None):
                        speaking_announced = False
                        await ws_send_json(server_state("listening"))

                    sc = getattr(message, "server_content", None)
                    if sc:
                        if getattr(sc, "interrupted", False):
                            # Flush browser playback immediately before any DB write
                            await ws_send_json(server_interrupted())
                            await ws_send_json(server_state("listening"))
                            speaking_announced = False
                            voice_session.interruptions_count += 1
                            if agent_buf.strip():
                                await ws_send_json(server_transcript("agent", agent_buf.strip(), final=True))
                                db.add(Transcript(session_id=voice_session.id, speaker="agent", text=agent_buf.strip()))
                                agent_buf = ""
                            db.commit()

                        in_tr = getattr(sc, "input_transcription", None)
                        if in_tr and getattr(in_tr, "text", None):
                            eng_buf += _clean_transcript(in_tr.text)
                            cleaned_in = eng_buf.strip()
                            if cleaned_in.lower() in {"<noise>", "[noise]"}:
                                eng_buf = ""
                            else:
                                is_final = bool(getattr(in_tr, "finished", False))
                                if cleaned_in:
                                    await ws_send_json(server_transcript("engineer", cleaned_in, final=is_final))
                                if is_final and cleaned_in:
                                    db.add(Transcript(session_id=voice_session.id, speaker="engineer", text=cleaned_in))
                                    voice_session.turns += 1
                                    db.commit()
                                    eng_buf = ""

                        out_tr = getattr(sc, "output_transcription", None)
                        if out_tr and getattr(out_tr, "text", None):
                            agent_buf += _clean_transcript(out_tr.text)
                            cleaned_out = agent_buf.strip()
                            is_final = bool(getattr(out_tr, "finished", False))
                            if cleaned_out:
                                await ws_send_json(server_transcript("agent", cleaned_out, final=is_final))
                            if is_final and cleaned_out:
                                db.add(Transcript(session_id=voice_session.id, speaker="agent", text=cleaned_out))
                                db.commit()
                                agent_buf = ""

                        model_turn = getattr(sc, "model_turn", None)
                        if model_turn and getattr(model_turn, "parts", None):
                            if not speaking_announced:
                                speaking_announced = True
                                await ws_send_json(server_state("speaking"))
                            for part in model_turn.parts:
                                inline = getattr(part, "inline_data", None)
                                if inline and getattr(inline, "data", None):
                                    raw_data = inline.data
                                    audio_bytes = (
                                        base64.b64decode(raw_data)
                                        if isinstance(raw_data, str)
                                        else bytes(raw_data)
                                    )
                                    if not first_chunk_recorded and last_input_ts is not None:
                                        first_chunk_recorded = True
                                        await _record_latency((time.perf_counter() - last_input_ts) * 1000.0, persist=False)
                                    await ws_send_bytes(audio_bytes)

                        if getattr(sc, "turn_complete", False):
                            speaking_announced = False
                            if agent_buf.strip():
                                await ws_send_json(server_transcript("agent", agent_buf.strip(), final=True))
                                db.add(Transcript(session_id=voice_session.id, speaker="agent", text=agent_buf.strip()))
                                agent_buf = ""
                            if eng_buf.strip() and eng_buf.strip().lower() not in {"<noise>", "[noise]"}:
                                await ws_send_json(server_transcript("engineer", eng_buf.strip(), final=True))
                                db.add(Transcript(session_id=voice_session.id, speaker="engineer", text=eng_buf.strip()))
                                voice_session.turns += 1
                                eng_buf = ""
                            db.commit()
                            await ws_send_json(server_state("listening"))
                            if should_reconnect:
                                return True

                    tc = getattr(message, "tool_call", None)
                    if tc and getattr(tc, "function_calls", None):
                        speaking_announced = False
                        await ws_send_json(server_state("thinking"))
                        fn_responses: list[types.FunctionResponse] = []
                        for fc in tc.function_calls:
                            await ws_send_json(server_action(fc.name, "running", f"Running {fc.name}...", 0))
                            res = execute_tool(db, ctx, fc.name, dict(fc.args or {}))
                            if ctx.job_id and not voice_session.job_id:
                                voice_session.job_id = ctx.job_id
                                db.commit()
                            await ws_send_json(
                                server_action(
                                    fc.name,
                                    "done" if res.get("ok", True) else "error",
                                    res.get("speak_hint", ""),
                                    res.get("_duration_ms", 0),
                                )
                            )
                            await _flush_pending_events()
                            fn_responses.append(
                                types.FunctionResponse(id=fc.id, name=fc.name, response=res)
                            )
                        await live_sess.send_tool_response(function_responses=fn_responses)

                if msg_count == 0 or should_reconnect:
                    return True
            return False

        def _build_live_config() -> types.LiveConnectConfig:
            cfg = db.scalar(select(AgentConfig).order_by(AgentConfig.version.desc()).limit(1))
            sys_prompt = build_system_instruction(
                db,
                engineer,
                job=db.get(Job, ctx.job_id) if ctx.job_id else None,
                customer=db.get(Customer, ctx.customer_id) if ctx.customer_id else None,
                language_hint=ctx.language,
            )
            return types.LiveConnectConfig(
                response_modalities=[types.Modality.AUDIO],
                speech_config=types.SpeechConfig(
                    voice_config=types.VoiceConfig(
                        prebuilt_voice_config=types.PrebuiltVoiceConfig(
                            voice_name=cfg.voice_name if cfg else "Kore"
                        )
                    )
                ),
                system_instruction=sys_prompt,
                tools=build_gemini_tools(cfg.enabled_tools if cfg and cfg.enabled_tools else None),
                input_audio_transcription=types.AudioTranscriptionConfig(),
                output_audio_transcription=types.AudioTranscriptionConfig(),
                context_window_compression=types.ContextWindowCompressionConfig(
                    sliding_window=types.SlidingWindow()
                ),
                session_resumption=types.SessionResumptionConfig(handle=resumption_handle),
                realtime_input_config=types.RealtimeInputConfig(
                    automatic_activity_detection=types.AutomaticActivityDetection(
                        start_of_speech_sensitivity=types.StartSensitivity.START_SENSITIVITY_HIGH,
                        end_of_speech_sensitivity=types.EndSensitivity.END_SENSITIVITY_LOW,
                        prefix_padding_ms=250,
                        silence_duration_ms=700,
                    ),
                    activity_handling=types.ActivityHandling.START_OF_ACTIVITY_INTERRUPTS,
                ),
            )

        async def _gemini_session_runner() -> None:
            connected_once = False
            consecutive_failures = 0
            while not stop_event.is_set():
                try:
                    async with live_client.aio.live.connect(
                        model=settings.gemini_live_model,
                        config=_build_live_config(),
                    ) as live_sess:
                        live_session_ref["session"] = live_sess
                        connected_once = True
                        consecutive_failures = 0
                        await ws_send_json(server_state("listening"))
                        await _maybe_send_greeting(live_sess)
                        reconnect = await _gemini_receive_pump(live_sess)
                        live_session_ref["session"] = None
                        if not reconnect or stop_event.is_set():
                            break
                        await asyncio.sleep(0.25)
                except asyncio.CancelledError:
                    live_session_ref["session"] = None
                    raise
                except Exception as exc:
                    live_session_ref["session"] = None
                    consecutive_failures += 1
                    if not connected_once and consecutive_failures >= 1:
                        raise
                    logger.warning(
                        "Gemini Live stream interrupted (attempt %s), resuming session: %s",
                        consecutive_failures,
                        exc,
                    )
                    if consecutive_failures >= 4:
                        raise
                    await asyncio.sleep(0.4 * consecutive_failures)

        async def _run_session_tasks() -> None:
            if live_client is not None:
                try:
                    await ws_send_json(server_state("listening"))
                    tasks = [
                        asyncio.create_task(_browser_pump(), name="browser_pump"),
                        asyncio.create_task(_approval_pump(), name="approval_pump"),
                        asyncio.create_task(_gemini_session_runner(), name="gemini_runner"),
                    ]
                    done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                    stop_event.set()
                    for t in pending:
                        t.cancel()
                    for t in done:
                        exc = t.exception()
                        if exc and not isinstance(exc, WebSocketDisconnect):
                            raise exc
                    return
                except WebSocketDisconnect:
                    raise
                except Exception as exc:
                    logger.warning("Gemini Live connection failed, keeping typed fallback active: %s", exc)
                    await ws_send_json(
                        server_error(
                            f"Live audio unavailable ({exc}). Typed mode is active and connected to {live_session_ref.get('persona_name', 'Gayatri')}."
                        )
                    )

            # Fallback / local dev without Live API credentials: keep WS open for typed mode & buttons
            stop_event.clear()
            await ws_send_json(server_state("listening"))
            tasks = [
                asyncio.create_task(_browser_pump(), name="browser_pump"),
                asyncio.create_task(_approval_pump(), name="approval_pump"),
            ]
            done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            stop_event.set()
            for t in pending:
                t.cancel()

        try:
            await asyncio.wait_for(
                _run_session_tasks(),
                timeout=float(settings.max_session_minutes * 60),
            )
        except asyncio.TimeoutError:
            await ws_send_json(server_error("Maximum session duration reached."))
        except WebSocketDisconnect:
            pass
    finally:
        if voice_session is not None:
            voice_session.ended_at = datetime.now(timezone.utc)
            db.commit()
        db.close()

