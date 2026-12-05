"""WebSocket /ws/session protocol tests and Live API WAV smoke test."""

import os
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app


def _login_sameer(client: TestClient) -> str:
    res = client.post("/api/auth/login", json={"identifier": "9876543210", "secret": "1234"}).json()
    return res["access_token"]


def test_ws_requires_valid_token():
    with TestClient(app) as client:
        with pytest.raises(Exception):
            with client.websocket_connect("/ws/session?token=badtoken"):
                pass


def test_ws_full_fallback_session_confirm_and_undo():
    with TestClient(app) as client:
        token = _login_sameer(client)
        headers = {"Authorization": f"Bearer {token}"}

        with client.websocket_connect(f"/ws/session?token={token}") as ws:
            first = ws.receive_json()
            assert first == {"type": "state", "value": "listening"}

            ws.send_json({"type": "start", "language_hint": "Hinglish"})
            assert ws.receive_json()["type"] == "state"

            # Send binary PCM16 chunk (simulates mic stream)
            ws.send_bytes(b"\x00\x01" * 320)

            # Send typed Hinglish utterance for hero customer
            ws.send_json({"type": "text", "text": "Gupta ji ke yahan compressor badla, warranty mein hai."})

            events = []
            for _ in range(20):
                ev = ws.receive_json()
                events.append(ev)
                if ev.get("type") == "state" and ev.get("value") == "listening":
                    break

            types_seen = [e["type"] for e in events]
            assert "transcript" in types_seen
            assert "action" in types_seen
            assert "draft" in types_seen

            draft_ev = next(e for e in reversed(events) if e["type"] == "draft")
            job_id = draft_ev["draft"]["job_id"]
            assert draft_ev["draft"]["warranty_decision"] == "out_of_warranty"

            # Engineer confirms paid billing
            ws.send_json({"type": "text", "text": "Haan paid bill kar do."})
            for _ in range(20):
                ev = ws.receive_json()
                if ev.get("type") == "state" and ev.get("value") == "listening":
                    break

            # Upload required documents via REST, then notify WS
            sample_plate = Path(__file__).resolve().parent.parent / "seed_data" / "serial_plate_gupta.png"
            for doc_type in ["serial_plate_photo", "customer_signoff"]:
                up = client.post(
                    "/api/documents",
                    headers=headers,
                    data={"job_id": str(job_id), "doc_type": doc_type},
                    files={"file": ("serial_plate_gupta.png", sample_plate.read_bytes(), "image/png")},
                )
                assert up.status_code == 201
                doc_id = up.json()["id"]
                ws.send_json({"type": "document_uploaded", "document_id": doc_id})
                ws.receive_json()  # draft
                ws.receive_json()  # agent readback transcript

            # Propose
            ws.send_json({"type": "text", "text": "Propose kar do."})
            prop_events = []
            for _ in range(20):
                ev = ws.receive_json()
                prop_events.append(ev)
                if ev.get("type") == "state" and ev.get("value") == "listening":
                    break
            last_draft = next(e for e in reversed(prop_events) if e["type"] == "draft")["draft"]
            assert last_draft["status"] == "proposed"

            # Tap Confirm button via WS
            ws.send_json({"type": "confirm_draft", "draft_id": job_id})
            confirm_events = [ws.receive_json(), ws.receive_json(), ws.receive_json(), ws.receive_json()]
            final_draft = next(e for e in confirm_events if e["type"] == "draft")["draft"]
            assert final_draft["status"] == "closed"

            # Record client latency
            ws.send_json({"type": "client_latency", "ms": 740.0})

            # Undo via WS
            ws.send_json({"type": "undo"})
            undo_events = [ws.receive_json(), ws.receive_json(), ws.receive_json()]
            reopened = next(e for e in undo_events if e["type"] == "draft")["draft"]
            assert reopened["status"] == "draft"

            ws.send_json({"type": "end"})


@pytest.mark.skipif(
    not os.environ.get("GEMINI_API_KEY") and not os.environ.get("GOOGLE_CLOUD_PROJECT"),
    reason="Live Gemini API smoke test requires GEMINI_API_KEY or GOOGLE_CLOUD_PROJECT",
)
def test_live_api_wav_smoke():
    """Real Gemini Live API smoke test sending 16 kHz WAV audio over /ws/session."""
    wav_path = Path(__file__).resolve().parent / "audio" / "sample_hinglish_clean_16k.wav"
    assert wav_path.exists()
    with wave.open(str(wav_path), "rb") as wf:
        assert wf.getframerate() == 16000
        pcm = wf.readframes(wf.getnframes())

    with TestClient(app) as client:
        token = _login_sameer(client)
        with client.websocket_connect(f"/ws/session?token={token}") as ws:
            ws.receive_json()  # state listening
            for i in range(0, len(pcm), 1280):
                ws.send_bytes(pcm[i : i + 1280])
            ws.send_json({"type": "text", "text": "Hello Saathi, can you hear me?"})
            got_reply = False
            for _ in range(30):
                msg = ws.receive()
                if msg.get("bytes") or (msg.get("text") and "transcript" in msg["text"]):
                    got_reply = True
                    break
            assert got_reply
            ws.send_json({"type": "end"})

