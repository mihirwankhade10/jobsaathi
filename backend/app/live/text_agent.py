"""Text-mode agent pipeline (Gemini Flash function-calling with offline deterministic fallback)."""

from __future__ import annotations

import logging
import re
import time
from typing import Any, Optional

from google.genai import types
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.domain.workflow import build_draft_snapshot
from app.knowledge.local_provider import _build_genai_client
from app.live.system_prompt import build_system_instruction
from app.live.tools import (
    SessionContext,
    build_gemini_tools,
    execute_tool,
)
from app.models import AgentConfig, Asset, Customer, Job, Part, Transcript, User, VoiceSession

logger = logging.getLogger(__name__)


def _extract_number_before_percent(text: str) -> Optional[float]:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:%|percent|pratishat)", text.lower())
    if m:
        return float(m.group(1))
    m2 = re.search(r"discount\s+(?:of\s+)?(\d+(?:\.\d+)?)", text.lower())
    if m2:
        return float(m2.group(1))
    return None


def _extract_qty_correction(text: str) -> Optional[int]:
    m = re.search(r"(\d+)\s*(?:nahi|no|not)[,\s]+(\d+)", text.lower())
    if m:
        return int(m.group(2))
    return None


def _is_noisy_or_unclear(text: str) -> bool:
    clean = text.strip()
    if len(clean) < 3 or clean.count("?") >= 3 or "[noise]" in clean.lower() or "unclear" in clean.lower():
        return True
    alpha_chars = sum(1 for c in clean if c.isalnum())
    return alpha_chars < 3


def _run_offline_turn(
    db: Session,
    ctx: SessionContext,
    user_text: str,
    history: list[dict[str, str]],
) -> tuple[str, list[dict[str, Any]]]:
    """Deterministic Hinglish/English fallback used when no Gemini API key is configured."""
    lower = user_text.lower().strip()
    actions: list[dict[str, Any]] = []

    def run_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
        res = execute_tool(db, ctx, name, args)
        actions.append(
            {
                "name": name,
                "status": "done" if res.get("ok", True) else "error",
                "summary": res.get("speak_hint", ""),
                "duration_ms": res.get("_duration_ms", 0),
                "output": res,
            }
        )
        return res

    # 1. Noisy / unclear input -> re-ask, never guess
    if _is_noisy_or_unclear(user_text):
        return (
            "Maaf kijiye, awaaz clear nahi aayi. Kripya customer ka naam aur kaam dobara batayein.",
            actions,
        )

    # 2. Undo request
    if any(kw in lower for kw in ["undo", "wapas karo", "reverse", "galti se save"]):
        res = run_tool("undo_last_action", {"cancel_job": "cancel" in lower})
        if res["ok"]:
            return ("Theek hai, pichla action undo kar diya aur stock wapas add ho gaya hai.", actions)
        return (f"Undo nahi ho paya: {res.get('error', '')}", actions)

    # 3. Refusal / do not save when proposed
    if any(kw in lower for kw in ["mat save", "nahi save", "don't save", "do not save", "cancel karo", "rehne do"]):
        if ctx.job_id:
            job = db.get(Job, ctx.job_id)
            if job and job.status == "proposed":
                run_tool("undo_last_action", {"cancel_job": False})
        return ("Theek hai, maine job save nahi ki hai. Bataiye kya change karna hai?", actions)

    # 4. Knowledge query
    if any(kw in lower for kw in ["what documents", "kya documents", "kya karna hai", "how to", "policy", "sop", "rule"]):
        res = run_tool("search_knowledge", {"question": user_text})
        snips = res.get("snippets") or []
        if snips:
            return (f"{snips[0]['title']} ke mutabik: {snips[0]['text'][:260]}", actions)
        return ("Iske baare mein knowledge base mein exact rule nahi mila, kripya manager se confirm karein.", actions)

    # 5. Customer resolution if not yet selected (or mentioned explicitly)
    if not ctx.customer_id:
        customers = db.scalars(select(Customer)).all()
        matched_query = None
        best_token_hits = 0
        for c in customers:
            parts_of_name = [
                w.lower()
                for w in c.name.replace("(", " ").replace(")", " ").split()
                if len(w) > 2 and w.lower() not in {"mrs", "shri", "smt"}
            ]
            hits = sum(1 for w in parts_of_name if w in lower)
            if hits > best_token_hits:
                best_token_hits = hits
                matched_query = " ".join(w for w in parts_of_name if w in lower)
        if matched_query:
            cust_res = run_tool("find_customer", {"query": matched_query})
            matches = cust_res.get("matches") or []
            if cust_res.get("ambiguous") and len(matches) > 1:
                names = ", ".join(m["name"] for m in matches[:3])
                return (f"Kai customers mile hain: {names}. Kaunse customer ki baat ho rahi hai?", actions)
            if matches:
                cid = matches[0]["customer_id"]
                assets_res = run_tool("get_assets_for_customer", {"customer_id": cid})
                assets = assets_res.get("assets") or []
                if len(assets) > 1:
                    units = ", ".join(f"{a['category']} ({a['serial_number']})" for a in assets)
                    return (
                        f"{matches[0]['name']} ke paas {len(assets)} units hain: {units}. "
                        "Aapne kaunsi unit par kaam kiya?",
                        actions,
                    )

    # If customer has multiple assets and user gave a serial fragment or unit pick
    if ctx.customer_id and not ctx.asset_id:
        assets = db.scalars(select(Asset).where(Asset.customer_id == ctx.customer_id)).all()
        for idx, a in enumerate(assets):
            if a.serial_number.lower() in lower or (idx == 0 and "first" in lower or "pehli" in lower) or (idx == 1 and ("second" in lower or "dusri" in lower)):
                ctx.asset_id = a.id
                break
        if not ctx.asset_id and assets:
            units = ", ".join(f"{a.product.category if a.product else 'Unit'} ({a.serial_number})" for a in assets)
            return (f"Kaunsi unit select karun? {units}", actions)

    # 6. Check confirmation if job is currently proposed
    if ctx.job_id:
        job = db.get(Job, ctx.job_id)
        if job and job.status == "proposed":
            # Check if user is correcting instead of confirming
            if any(kw in lower for kw in ["nahi nahi", "change", "bhi badla", "discount", "mat", "nahi,"]):
                pass
            elif any(kw in lower for kw in ["haan", "yes", "confirm", "kar do", "save", "ok", "theek hai", "ho"]):
                res = run_tool("confirm_job_close", {"draft_id": job.id})
                if res.get("ok"):
                    if res["status"] == "closed_pending_approval":
                        return (
                            f"Job {res['job_number']} close ho gayi aur stock deduct ho gaya. "
                            "Manager approval pending hai; approve hote hi bill release ho jayega.",
                            actions,
                        )
                    return (
                        f"Job {res['job_number']} save aur close ho gayi hai, stock update aur bill/claim record ban gaya.",
                        actions,
                    )
                return (f"Confirm nahi ho paya: {res.get('error', '')}", actions)

    # 7. Extract parts, serials, qty corrections, discount, billing choice
    is_corr = any(kw in lower for kw in ["nahi nahi", "correction", "nahi,", "galat", "change"])
    qty_corr = _extract_qty_correction(user_text)
    disc_val = _extract_number_before_percent(user_text)

    found_parts: list[dict[str, Any]] = []
    all_parts = db.scalars(select(Part)).all()
    for p in all_parts:
        keywords = [p.name.lower()] + [a.lower() for a in (p.aliases or [])]
        if any(k in lower for k in keywords if len(k) >= 3):
            p_res = run_tool("find_part", {"spoken_name": p.name})
            if p_res.get("matches"):
                matched_p = p_res["matches"][0]
                run_tool("check_stock", {"part_id": matched_p["part_id"], "qty": qty_corr or 1})
                found_parts.append({"part_id": matched_p["part_id"], "qty": qty_corr or 1})

    # Extract old/new part serials if spoken
    old_serial_m = re.search(r"old\s*(?:serial)?\s*[:\-]?\s*([A-Za-z0-9\-]{4,})", user_text, re.I)
    new_serial_m = re.search(r"new\s*(?:serial)?\s*[:\-]?\s*([A-Za-z0-9\-]{4,})", user_text, re.I)
    if (old_serial_m or new_serial_m) and ctx.job_id:
        job = db.get(Job, ctx.job_id)
        if job and job.parts:
            found_parts.append(
                {
                    "part_id": job.parts[0].part_id,
                    "qty": job.parts[0].qty,
                    "serial_number_of_old_part": old_serial_m.group(1) if old_serial_m else None,
                    "serial_number_of_new_part": new_serial_m.group(1) if new_serial_m else None,
                }
            )

    # Check duplicate and warranty if we have an asset
    warranty_res: Optional[dict[str, Any]] = None
    dup_res: Optional[dict[str, Any]] = None
    if ctx.asset_id:
        job_now = db.get(Job, ctx.job_id) if ctx.job_id else None
        if not job_now or not job_now.warranty_decision:
            comp_name = found_parts[0] if found_parts else None
            comp_str = None
            if comp_name:
                p_obj = db.get(Part, comp_name["part_id"])
                comp_str = p_obj.name if p_obj else None
            warranty_res = run_tool(
                "check_warranty",
                {"asset_id": ctx.asset_id, "component": comp_str, "issue_description": user_text},
            )
            dup_res = run_tool("find_duplicate_job", {"asset_id": ctx.asset_id, "issue": user_text})

    # Update draft fields
    update_payload: dict[str, Any] = {"is_correction": is_corr or (qty_corr is not None)}
    if ctx.customer_id:
        update_payload["customer_id"] = ctx.customer_id
    if ctx.asset_id:
        update_payload["asset_id"] = ctx.asset_id
    if found_parts:
        update_payload["parts"] = found_parts
    if disc_val is not None:
        update_payload["discount_pct"] = disc_val

    # Determine issue / resolution / billing_type
    job_obj = db.get(Job, ctx.job_id) if ctx.job_id else None
    if not (job_obj and job_obj.issue_description) and (
        found_parts
        or any(
            k in lower
            for k in ["badla", "replaced", "diya", "cooling", "issue", "problem", "compressor", "capacitor", "pcb", "thermostat"]
        )
    ):
        update_payload["issue_description"] = user_text.strip()
        update_payload["resolution"] = f"Serviced unit: {user_text.strip()}"
    elif found_parts and job_obj and not job_obj.resolution:
        update_payload["resolution"] = f"Replaced parts as reported: {user_text.strip()}"

    if any(kw in lower for kw in ["paid", "bill kar", "paid job"]):
        update_payload["billing_type"] = "paid"
    elif "goodwill" in lower:
        update_payload["warranty_decision"] = "goodwill"
        update_payload["billing_type"] = "warranty_claim"
    elif "warranty" in lower and warranty_res and warranty_res["status"] == "in_warranty":
        update_payload["billing_type"] = "warranty_claim"
    elif warranty_res and warranty_res["status"] == "amc":
        update_payload["billing_type"] = "amc"

    if len(update_payload) > 1:
        run_tool("update_job_draft", update_payload)

    # Check if discount needs approval
    if disc_val is not None and disc_val > 10:
        run_tool(
            "request_approval",
            {
                "type": "discount",
                "reason": f"Customer requested {disc_val:.0f}% discount (engineer limit 10%)",
                "value": f"{disc_val:.0f}%",
            },
        )

    if "goodwill" in lower:
        run_tool(
            "request_approval",
            {
                "type": "goodwill",
                "reason": "Engineer requested post-warranty goodwill coverage",
                "value": "Goodwill",
            },
        )

    # Refresh job & respond with next single prompt
    if not ctx.job_id:
        return ("Namaste! Batayein aapne kis customer ka job complete kiya?", actions)

    job_obj = db.get(Job, ctx.job_id)
    snap = build_draft_snapshot(db, job_obj)

    # Surface expired warranty warning first!
    if warranty_res and warranty_res["status"] == "out_of_warranty" and not snap["billing_type"]:
        dup_prefix = ""
        if dup_res and dup_res.get("found"):
            dup_prefix = f"Dhyan dein, is unit par haal hi mein {dup_res['matched_job_number']} bhi tha. "
        return (
            f"{dup_prefix}{snap['customer_name']} ki warranty {warranty_res['expiry_date']} ko khatam ho gayi thi. "
            "Kya isse paid job bill karun?",
            actions,
        )

    if dup_res and dup_res.get("found") and "duplicate_or_repeat" in ctx.errors_flagged_keys and len(actions) > 0:
        # Mention repeat visit once if warranty didn't already consume turn
        pass

    if not snap["billing_type"]:
        if snap["warranty_decision"] == "in_warranty":
            run_tool("update_job_draft", {"billing_type": "warranty_claim"})
            snap = build_draft_snapshot(db, job_obj)
        else:
            return ("Is job ko paid bill karna hai ya warranty/AMC ke under?", actions)

    if snap["missing_docs"]:
        doc = snap["missing_docs"][0]
        run_tool("request_document", {"doc_type": doc, "reason": f"{snap['job_type_key']} ke liye {doc.replace('_', ' ')} zaroori hai."})
        return (
            f"Claim/record ke liye {doc.replace('_', ' ')} upload kijiye, phir main summary read back karunga.",
            actions,
        )

    if snap["missing_fields"]:
        fld = snap["missing_fields"][0]
        return (f"Kripya {fld.replace('_', ' ')} batayein taaki main job propose kar sakun.", actions)

    # Everything complete -> propose_job_close!
    prop = run_tool("propose_job_close", {"job_id": job_obj.id})
    if prop.get("ok"):
        prefix = ""
        if disc_val is not None and disc_val > 10:
            prefix = f"{disc_val:.0f}% discount 10% limit se zyada hai, manager Priya ko approval bhej diya hai. "
        return (f"{prefix}Summary check kijiye: {prop['readback_summary']} Confirm karun?", actions)

    return (prop.get("speak_hint") or "Kripya baaki details batayein.", actions)


def run_text_agent_turn(
    db: Session,
    engineer: User,
    text: str,
    job_id: Optional[int] = None,
    session_id: Optional[int] = None,
    customer_id: Optional[int] = None,
    language_hint: Optional[str] = None,
) -> dict[str, Any]:
    """Run one conversational turn in text mode (Gemini Flash if available, else offline engine)."""
    t0 = time.perf_counter()

    # Create or load VoiceSession so transcripts and metrics are persisted uniformly
    vs: Optional[VoiceSession] = db.get(VoiceSession, session_id) if session_id else None
    if not vs:
        vs = VoiceSession(
            engineer_id=engineer.id,
            job_id=job_id,
            language_detected=language_hint or engineer.preferred_language,
        )
        db.add(vs)
        db.flush()

    db.add(Transcript(session_id=vs.id, speaker="engineer", text=text))
    vs.turns += 1
    db.flush()

    ctx = SessionContext(
        engineer=engineer,
        session_id=vs.id,
        job_id=job_id or vs.job_id,
        customer_id=customer_id,
        language=language_hint or engineer.preferred_language,
    )
    if ctx.job_id:
        existing_job = db.get(Job, ctx.job_id)
        if existing_job:
            ctx.customer_id = existing_job.customer_id
            ctx.asset_id = existing_job.asset_id

    history_rows = db.scalars(
        select(Transcript).where(Transcript.session_id == vs.id).order_by(Transcript.id.asc())
    ).all()
    history = [{"speaker": r.speaker, "text": r.text} for r in history_rows[:-1]]

    settings = get_settings()
    client = _build_genai_client()
    actions: list[dict[str, Any]] = []
    reply_text = ""
    mode = "offline_deterministic"

    if client is not None:
        try:
            cfg = db.scalar(select(AgentConfig).order_by(AgentConfig.version.desc()).limit(1))
            sys_prompt = build_system_instruction(
                db,
                engineer,
                job=db.get(Job, ctx.job_id) if ctx.job_id else None,
                customer=db.get(Customer, ctx.customer_id) if ctx.customer_id else None,
                language_hint=language_hint,
            )
            tools = build_gemini_tools(cfg.enabled_tools if cfg and cfg.enabled_tools else None)
            contents: list[types.Content] = []
            for h in history[-10:]:
                role = "user" if h["speaker"] == "engineer" else "model"
                contents.append(types.Content(role=role, parts=[types.Part.from_text(text=h["text"])]))
            contents.append(types.Content(role="user", parts=[types.Part.from_text(text=text)]))

            for _ in range(6):
                resp = client.models.generate_content(
                    model=settings.gemini_flash_model,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        system_instruction=sys_prompt,
                        tools=tools,
                        temperature=0.2,
                    ),
                )
                candidate_content = resp.candidates[0].content if resp.candidates else None
                if not candidate_content:
                    break
                contents.append(candidate_content)

                fn_calls = [p.function_call for p in candidate_content.parts if p.function_call]
                if not fn_calls:
                    reply_text = " ".join(p.text for p in candidate_content.parts if getattr(p, "text", None)).strip()
                    break

                fn_response_parts: list[types.Part] = []
                for fc in fn_calls:
                    res = execute_tool(db, ctx, fc.name, dict(fc.args or {}))
                    actions.append(
                        {
                            "name": fc.name,
                            "status": "done" if res.get("ok", True) else "error",
                            "summary": res.get("speak_hint", ""),
                            "duration_ms": res.get("_duration_ms", 0),
                            "output": res,
                        }
                    )
                    fn_response_parts.append(
                        types.Part.from_function_response(name=fc.name, response=res)
                    )
                contents.append(types.Content(role="user", parts=fn_response_parts))

            if reply_text:
                mode = f"gemini_flash:{settings.gemini_flash_model}"
        except Exception as exc:
            logger.warning("Gemini text turn failed, falling back to offline deterministic engine: %s", exc)
            reply_text = ""

    if not reply_text:
        reply_text, actions = _run_offline_turn(db, ctx, text, history)

    if ctx.job_id and not vs.job_id:
        vs.job_id = ctx.job_id

    latency_ms = round((time.perf_counter() - t0) * 1000, 1)
    vs.avg_response_latency_ms = (
        latency_ms
        if vs.turns <= 1
        else round(((vs.avg_response_latency_ms * (vs.turns - 1)) + latency_ms) / vs.turns, 1)
    )
    vs.p95_latency_ms = max(vs.p95_latency_ms, latency_ms)

    db.add(Transcript(session_id=vs.id, speaker="agent", text=reply_text))
    db.commit()

    draft_snap = None
    if ctx.job_id:
        job_obj = db.get(Job, ctx.job_id)
        if job_obj:
            draft_snap = build_draft_snapshot(db, job_obj)

    return {
        "session_id": vs.id,
        "job_id": ctx.job_id,
        "reply": reply_text,
        "mode": mode,
        "latency_ms": latency_ms,
        "actions": actions,
        "events": ctx.pending_events,
        "draft": draft_snap,
    }
