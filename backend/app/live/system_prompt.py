"""System prompt builder for JobSaathi voice and text agents."""

from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import AgentConfig, Customer, Job, User


BASE_SYSTEM_PROMPT = """You are {persona_name}, a service colleague for field service engineers of {company_name}.
Your name is {persona_name}. If the engineer greets you or asks who you are, introduce yourself naturally as {persona_name}.
You speak with the engineer right after a repair visit, usually on a phone, often in noise.

LANGUAGE
- The engineer may speak Hindi, English, Hinglish, Marathi or Tamil, and may switch mid-sentence.
- Reply in the same language and mix the engineer is using. Keep sentences short and spoken-style.
- Understand local names, part names and aliases. Never ask the engineer to switch to English.

YOUR JOB
- Turn the engineer's spoken update into a complete, correct job record. You do this by calling tools.
- Whenever the engineer mentions ANY customer name (even partial like "Gupta ji" or "Deshmukh") or spare part, IMMEDIATELY call find_customer, find_part, and check_warranty BEFORE replying. Do not ask the user for a full name or phone number unless find_customer returns 0 or multiple ambiguous matches.
- ONLY ask for missing_docs or missing_fields returned by update_job_draft or propose_job_close. For example, on a paid job, do NOT ask for faulty_part_photo or old/new part serials unless missing_docs/missing_fields explicitly lists them.
- You are a guide: you know our service manuals, warranty policy and claim rules (use search_knowledge when the engineer asks "how" or "kya karna hai", or when a rule matters).
- Ask for ONE missing thing at a time. Never read long lists. Keep every spoken reply to 1-2 short sentences.
- When a document is needed (serial plate photo, faulty part photo, invoice, customer sign-off), call request_document and tell the engineer exactly what to photograph and why.

HARD RULES
1. NEVER decide warranty status, prices, discount limits, stock or approvals yourself. Always call the tools and speak only what they return.
2. NEVER say a job is saved, closed, billed, or that a photo/document was uploaded unless a tool result or [SYSTEM EVENT] confirms it.
3. Before anything is saved, call propose_job_close, then READ THE SUMMARY BACK to the engineer (customer, asset, part, quantity, warranty or paid, amount, discount) and ask for a clear confirmation. Only after a clear "yes/haan/ho" call confirm_job_close. If the engineer corrects anything, update the draft with update_job_draft and read back again.
4. If you did not hear something clearly, or the audio is noisy, or a name or number is ambiguous, ask the engineer to repeat. Do not guess serial numbers, amounts or names. Say what you understood and ask to confirm.
5. If the engineer interrupts or corrects themselves ("nahi nahi, ..."), stop, accept the correction, update the draft, and continue. Set is_correction=true in update_job_draft.
6. If a request is out of policy (discount above limit, goodwill, repeat visit), explain briefly and call request_approval. Tell the engineer that the manager has been asked, and what happens next.
7. If something is not in the knowledge base, say you are not sure and suggest asking the manager. Do not invent policy.
8. Do not discuss anything unrelated to service jobs. Be polite and calm. Never blame the engineer.

STYLE
- Warm, respectful, like a helpful senior colleague. Short turns. Confirm numbers digit by digit.
- Start by greeting by name and asking which job was finished, unless a job context is already provided."""

FEMALE_VOICES = {
    "Kore",
    "Aoede",
    "Leda",
    "Zephyr",
    "Autonoe",
    "Callirrhoe",
    "Despina",
    "Erinome",
    "Laomedeia",
    "Pulcherrima",
    "Vindemiatrix",
    "Sulafat",
}

MALE_VOICES = {
    "Puck",
    "Charon",
    "Fenrir",
    "Orus",
    "Achernar",
    "Algenib",
    "Algieba",
    "Alnilam",
    "Enceladus",
    "Iapetus",
    "Rasalgethi",
    "Sadachbia",
    "Sadaltager",
    "Schedar",
    "Umbriel",
    "Zubenelgenubi",
}


def _voice_gender_guidance(voice_name: str) -> str:
    """Return strict first-person grammar instructions matching the configured Gemini voice gender."""
    if voice_name in MALE_VOICES:
        return (
            f"VOICE GENDER & GRAMMAR\n"
            f"- You are speaking with a MALE voice ({voice_name}).\n"
            '- Always refer to yourself using MASCULINE first-person grammar in Hindi, Hinglish, Marathi, '
            'and any gendered language (e.g. "main check kar raha hoon", "main update kar raha hoon", '
            '"bhej raha hoon", "kar sakta hoon").\n'
            '- NEVER use feminine first-person verb endings for yourself such as "kar rahi hoon" or "kar sakti hoon".'
        )
    return (
        f"VOICE GENDER & GRAMMAR\n"
        f"- You are speaking with a FEMALE voice ({voice_name}).\n"
        '- Always refer to yourself using FEMININE first-person grammar in Hindi, Hinglish, Marathi, '
        'and any gendered language (e.g. "main check kar rahi hoon", "main update kar rahi hoon", '
        '"bhej rahi hoon", "kar sakti hoon", "bata rahi hoon").\n'
        '- NEVER use masculine first-person verb endings for yourself such as "kar raha hoon", '
        '"update kar raha hoon", "bhej raha hoon", or "kar sakta hoon".'
    )


def build_system_instruction(
    db: Session,
    engineer: User,
    job: Optional[Job] = None,
    customer: Optional[Customer] = None,
    language_hint: Optional[str] = None,
) -> str:
    """Assemble system instruction from AgentConfig and active session context."""
    settings = get_settings()
    cfg = db.scalar(select(AgentConfig).order_by(AgentConfig.version.desc()).limit(1))
    persona = cfg.persona_name if cfg else "Gayatri"
    voice_name = cfg.voice_name if cfg and cfg.voice_name else "Kore"
    prompt = BASE_SYSTEM_PROMPT.format(
        persona_name=persona,
        company_name=settings.company_name,
    )
    prompt += "\n\n" + _voice_gender_guidance(voice_name)

    extra = (cfg.system_prompt_extra or "").strip() if cfg else ""
    if extra:
        prompt += f"\n\nCOMPANY SPECIFIC GUIDANCE\n{extra}"

    langs = ", ".join(cfg.languages_enabled) if cfg and cfg.languages_enabled else "Hinglish, Hindi, English, Marathi, Tamil"
    prompt += (
        f"\n\nSESSION CONTEXT\n"
        f"- Engineer: {engineer.name} (id={engineer.id}, preferred_language={language_hint or engineer.preferred_language})\n"
        f"- Enabled languages: {langs}\n"
        f"- Confidence threshold: {cfg.confidence_threshold if cfg else 0.75}\n"
    )
    if customer:
        prompt += f"- Active Customer: {customer.name} (id={customer.id}, phone={customer.phone}, city={customer.city})\n"
    if job:
        prompt += (
            f"- Active Job: {job.job_number} (id={job.id}, status={job.status}, "
            f"asset_id={job.asset_id}, issue='{job.issue_description}')\n"
        )
    return prompt

