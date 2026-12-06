"""Idempotent database seed script for CoolBreeze Appliances."""

from __future__ import annotations

import hashlib
import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import hash_secret
from app.config import get_settings
from app.db import SessionLocal, init_db
from app.domain.rules import DEFAULT_DOC_REQUIREMENTS
from app.models import (
    AgentAction,
    AgentConfig,
    Approval,
    Asset,
    Customer,
    DailySummary,
    DocumentRequirement,
    Job,
    JobPart,
    KnowledgeChunk,
    KnowledgeDocument,
    Part,
    Policy,
    Product,
    SystemSettings,
    Transcript,
    User,
    VoiceSession,
)

SEED_DATA_DIR = Path(__file__).resolve().parents[1] / "seed_data"
KNOWLEDGE_DIR = SEED_DATA_DIR / "knowledge"


def _deterministic_embedding(text: str, dims: int = 128) -> list[float]:
    """Generate a deterministic normalized pseudo-embedding when offline/no API key."""
    vec = [0.0] * dims
    tokens = [t.strip(".,:;!?()[]{}\"'").lower() for t in text.split() if t.strip()]
    if not tokens:
        return vec
    for tok in tokens:
        digest = hashlib.sha256(tok.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:2], "big") % dims
        sign = 1.0 if digest[2] % 2 == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [round(v / norm, 6) for v in vec]


def generate_sample_serial_plates() -> list[Path]:
    """Generate crisp sample serial-plate PNGs for local photo-upload testing."""
    SEED_DATA_DIR.mkdir(parents=True, exist_ok=True)
    samples = [
        ("serial_plate_gupta.png", "COOLBREEZE APPLIANCES", "CB-SAC-15T-INV", "CBAC2020031501", "2021-03"),
        ("serial_plate_deshmukh.png", "COOLBREEZE APPLIANCES", "CB-SAC-15T-INV", "CBAC2024081002", "2024-08"),
    ]
    created: list[Path] = []
    for filename, brand, model, serial, mfg in samples:
        out_path = SEED_DATA_DIR / filename
        if out_path.exists():
            created.append(out_path)
            continue
        img = Image.new("RGB", (760, 360), color=(236, 241, 247))
        draw = ImageDraw.Draw(img)
        draw.rectangle([(16, 16), (744, 344)], outline=(30, 58, 138), width=4)
        draw.rectangle([(16, 16), (744, 78)], fill=(30, 58, 138))
        draw.text((36, 36), f"{brand} - OUTDOOR UNIT NAMEPLATE", fill=(255, 255, 255))
        draw.text((36, 108), f"MODEL NO   : {model}", fill=(15, 23, 42))
        draw.text((36, 152), f"SERIAL NO  : {serial}", fill=(15, 23, 42))
        draw.text((36, 196), f"MFG DATE   : {mfg}", fill=(15, 23, 42))
        draw.text((36, 240), "REFRIGERANT: R32 / 850g | 230V~ 50Hz", fill=(71, 85, 105))
        draw.text((36, 286), "AUTHORIZED SERVICE ONLY - COOLBREEZE INDIA", fill=(71, 85, 105))
        img.save(out_path, format="PNG")
        created.append(out_path)
    return created


def seed_database(db: Session) -> dict[str, Any]:
    """Populate CoolBreeze Appliances seed data idempotently."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    today = date.today()

    generate_sample_serial_plates()

    # 1. System Settings
    if not db.scalar(select(SystemSettings).limit(1)):
        db.add(
            SystemSettings(
                company_name=settings.company_name,
                cost_per_job_baseline_inr=3.0,
                manual_baseline_seconds=420,
                voice_baseline_seconds=65,
                claim_rejection_baseline_pct=8.0,
                demo_mode=settings.demo_mode,
            )
        )
        db.flush()

    # 2. Users
    def ensure_user(
        name: str,
        email: str,
        phone: str,
        secret: str,
        role: str,
        lang: str,
        manager_id: int | None = None,
    ) -> User:
        existing = db.scalar(select(User).where(User.email == email))
        if existing:
            return existing
        u = User(
            name=name,
            email=email,
            phone=phone,
            password_hash=hash_secret(secret),
            role=role,
            preferred_language=lang,
            manager_id=manager_id,
            active=True,
        )
        db.add(u)
        db.flush()
        return u

    admin = ensure_user("Aarav Mehta", "admin@coolbreeze.test", "9900000001", "admin123", "admin", "English")
    priya = ensure_user("Priya Nair", "priya@coolbreeze.test", "9900000002", "manager123", "manager", "English")
    sameer = ensure_user("Sameer Khan", "sameer@coolbreeze.test", "9876543210", "1234", "engineer", "Hinglish", priya.id)
    ravi = ensure_user("Ravi Patil", "ravi@coolbreeze.test", "9876543211", "1234", "engineer", "Marathi", priya.id)
    imran = ensure_user("Imran Shaikh", "imran@coolbreeze.test", "9876543212", "1234", "engineer", "Tamil", priya.id)

    # 3. Products
    product_specs = [
        ("Split AC", "CB-SAC-15T-INV", 12, 60, {"compressor": 60, "pcb": 24}),
        ("Window AC", "CB-WAC-15T-STD", 12, 60, {"compressor": 60}),
        ("Refrigerator", "CB-REF-320L-INV", 12, 120, {"compressor": 120, "pcb": 24}),
        ("Washing Machine", "CB-WM-75KG-DD", 24, 60, {"motor": 60, "pcb": 24}),
    ]
    products: dict[str, Product] = {}
    for cat, model, wm_prod, wm_comp, comp_map in product_specs:
        prod = db.scalar(select(Product).where(Product.model == model))
        if not prod:
            prod = Product(
                category=cat,
                model=model,
                warranty_months_product=wm_prod,
                warranty_months_compressor=wm_comp,
                component_warranties=comp_map,
            )
            db.add(prod)
            db.flush()
        products[model] = prod

    # 4. Customers & Assets (20+ customers, including all required edge cases)
    customer_asset_specs = [
        # Hero scenario: Gupta ji - expired in March 2026
        ("Rajesh Gupta (Gupta ji)", "9811100001", "Flat 302, Shanti Residency, Andheri West", "Mumbai", "Hinglish",
         [("CB-SAC-15T-INV", "CBAC2020031501", date(2021, 3, 31), date(2021, 3, 31), date(2026, 3, 31), False, None)]),
        # In-warranty compressor scenario: Mrs. Deshmukh
        ("Mrs. Sunita Deshmukh", "9811100002", "B-14, Gulmohar Park, Kothrud", "Pune", "Marathi",
         [("CB-SAC-15T-INV", "CBAC2024081002", date(2024, 8, 10), date(2024, 8, 10), date(2025, 8, 10), False, None)]),
        # Two similar assets for disambiguation: Vikram Sharma
        ("Vikram Sharma", "9811100003", "Plot 45, Indiranagar 2nd Stage", "Bengaluru", "Hinglish",
         [
             ("CB-SAC-15T-INV", "CBAC2025011003", date(2025, 1, 10), date(2025, 1, 10), date(2027, 1, 10), False, None),
             ("CB-SAC-15T-INV", "CBAC2025011004", date(2025, 1, 10), date(2025, 1, 10), date(2027, 1, 10), False, None),
         ]),
        # Recent job on same asset (duplicate / repeat visit): Anita Verma
        ("Anita Verma", "9811100004", "12B, Vasant Kunj Sector C", "Delhi", "Hinglish",
         [("CB-SAC-15T-INV", "CBAC2025041505", date(2025, 4, 15), date(2025, 4, 15), date(2027, 4, 15), False, None)]),
        # Active AMC customer: Suresh Nair
        ("Suresh Nair", "9811100005", "401, Marina Heights, Adyar", "Chennai", "Tamil",
         [("CB-SAC-15T-INV", "CBAC2022061206", date(2022, 6, 12), date(2022, 6, 12), date(2023, 6, 12), True, date(2027, 6, 30))]),
        ("Deepak Joshi", "9811100006", "22, Shivaji Nagar", "Pune", "Marathi",
         [("CB-REF-320L-INV", "CBRF2024021007", date(2024, 2, 10), date(2024, 2, 10), date(2025, 2, 10), False, None)]),
        ("Meena Iyer", "9811100007", "7, Besant Nagar 4th Ave", "Chennai", "Tamil",
         [("CB-WM-75KG-DD", "CBWM2025052008", date(2025, 5, 20), date(2025, 5, 20), date(2027, 5, 20), False, None)]),
        ("Rohan Kulkarni", "9811100008", "902, Lakeview Towers, Powai", "Mumbai", "Hinglish",
         [("CB-SAC-15T-INV", "CBAC2025110109", date(2025, 11, 1), date(2025, 11, 1), date(2027, 11, 1), False, None)]),
        ("Kavita Reddy", "9811100009", "18, Jubilee Hills Road 5", "Hyderabad", "English",
         [("CB-SAC-15T-INV", "CBAC2020091210", date(2020, 9, 12), date(2020, 9, 12), date(2021, 9, 12), False, None)]),
        ("Manoj Tiwari", "9811100010", "55, Gomti Nagar Extension", "Lucknow", "Hindi",
         [("CB-WAC-15T-STD", "CBWA2023071511", date(2023, 7, 15), date(2023, 7, 15), date(2024, 7, 15), False, None)]),
        ("Farhan Siddiqui", "9811100011", "11, Bandra West Pali Hill", "Mumbai", "Hinglish",
         [("CB-SAC-15T-INV", "CBAC2026011012", date(2026, 1, 10), date(2026, 1, 10), date(2027, 1, 10), False, None)]),
        ("Pooja Malhotra", "9811100012", "84, DLF Phase 2", "Gurugram", "Hinglish",
         [("CB-REF-320L-INV", "CBRF2026020513", date(2026, 2, 5), date(2026, 2, 5), date(2027, 2, 5), False, None)]),
        ("Arjun Menon", "9811100013", "31, Panampilly Nagar", "Kochi", "English",
         [("CB-WM-75KG-DD", "CBWM2023041814", date(2023, 4, 18), date(2023, 4, 18), date(2025, 4, 18), True, date(2027, 4, 18))]),
        ("Neha Bansal", "9811100014", "105, Civil Lines", "Jaipur", "Hindi",
         [("CB-SAC-15T-INV", "CBAC2024062015", date(2024, 6, 20), date(2024, 6, 20), date(2025, 6, 20), False, None)]),
        ("Karthik Subramanian", "9811100015", "62, T Nagar North Usman Rd", "Chennai", "Tamil",
         [("CB-SAC-15T-INV", "CBAC2025090116", date(2025, 9, 1), date(2025, 9, 1), date(2026, 9, 1), False, None)]),
        ("Sneha Patil", "9811100016", "44, Baner Pashan Link Rd", "Pune", "Marathi",
         [("CB-WAC-15T-STD", "CBWA2025120117", date(2025, 12, 1), date(2025, 12, 1), date(2027, 12, 1), False, None)]),
        ("Harish Aggarwal", "9811100017", "209, Rohini Sector 9", "Delhi", "Hinglish",
         [("CB-SAC-15T-INV", "CBAC2021081518", date(2021, 8, 15), date(2021, 8, 15), date(2022, 8, 15), False, None)]),
        ("Lakshmi Venkatesh", "9811100018", "15, Malleswaram 8th Cross", "Bengaluru", "English",
         [("CB-REF-320L-INV", "CBRF2025031119", date(2025, 3, 11), date(2025, 3, 11), date(2027, 3, 11), False, None)]),
        ("Gaurav Chawla", "9811100019", "78, Model Town", "Ludhiana", "Hinglish",
         [("CB-WM-75KG-DD", "CBWM2022101020", date(2022, 10, 10), date(2022, 10, 10), date(2024, 10, 10), False, None)]),
        ("Zoya Khan", "9811100020", "502, Lokhandwala Complex", "Mumbai", "Hinglish",
         [("CB-SAC-15T-INV", "CBAC2026040121", date(2026, 4, 1), date(2026, 4, 1), date(2027, 4, 1), False, None)]),
    ]

    customers_by_phone: dict[str, Customer] = {}
    assets_by_serial: dict[str, Asset] = {}
    for cname, phone, addr, city, lang, asset_list in customer_asset_specs:
        cust = db.scalar(select(Customer).where(Customer.phone == phone))
        if not cust:
            cust = Customer(name=cname, phone=phone, address=addr, city=city, preferred_language=lang)
            db.add(cust)
            db.flush()
        customers_by_phone[phone] = cust
        for model_key, serial, p_date, w_start, w_end, amc_act, amc_end in asset_list:
            asset = db.scalar(select(Asset).where(Asset.serial_number == serial))
            if not asset:
                asset = Asset(
                    customer_id=cust.id,
                    product_id=products[model_key].id,
                    serial_number=serial,
                    purchase_date=p_date,
                    warranty_start=w_start,
                    warranty_end=w_end,
                    amc_active=amc_act,
                    amc_end=amc_end,
                )
                db.add(asset)
                db.flush()
            assets_by_serial[serial] = asset

    # 5. Parts (20 parts with Hindi/Hinglish aliases)
    part_specs = [
        ("PART-COMP-15T", "Inverter Compressor 1.5T", ["compressor", "kampressar", "kompressor", "comp"], 4200.0, 12, 4, True, "compressor"),
        ("PART-CAP-35", "Run Capacitor 35uF", ["capacitor", "kapasitar", "cap", "condenser cap"], 350.0, 6, 5, True, "general"),
        ("PART-PCB-INV", "Inverter Main PCB Board", ["pcb", "control board", "motherboard", "circuit board", "board"], 2850.0, 3, 3, True, "pcb"),
        ("PART-FAN-ODU", "Outdoor Condenser Fan Motor", ["fan motor", "pankha motor", "outdoor fan", "odu motor"], 1450.0, 9, 3, True, "general"),
        ("PART-FAN-IDU", "Indoor Blower Motor", ["blower motor", "indoor fan", "idu motor"], 1350.0, 8, 3, True, "general"),
        ("PART-THERM-COIL", "Coil Thermistor Sensor", ["thermistor", "sensor", "temperature sensor", "coil sensor"], 280.0, 22, 6, True, "general"),
        ("PART-GAS-R32", "R32 Refrigerant Gas Refill (850g)", ["gas", "r32", "gas refill", "refrigerant", "coolant"], 1600.0, 18, 5, True, "general"),
        ("PART-REM-STD", "Universal AC Remote", ["remote", "remote control", "rimot"], 450.0, 15, 4, False, "general"),
        ("PART-DRAIN-2M", "Flexible Drain Pipe 2m", ["drain pipe", "pipe", "paani pipe"], 180.0, 30, 8, False, "general"),
        ("PART-FILT-IDU", "Washable Air Filter Pair", ["filter", "jaali", "air filter", "mesh"], 240.0, 25, 8, False, "general"),
        ("PART-SWING-MTR", "Louver Swing Stepper Motor", ["swing motor", "flap motor"], 420.0, 11, 3, True, "general"),
        ("PART-FLARE-12", "Brass Flare Nut Set (1/2 & 1/4)", ["flare nut", "brass nut", "nut"], 140.0, 40, 10, False, "general"),
        ("PART-COPPER-1M", "Insulated Copper Pipe 1m", ["copper pipe", "taamba pipe"], 520.0, 20, 5, False, "general"),
        ("PART-OLP-15T", "Compressor Overload Protector", ["overload", "olp", "protector"], 260.0, 14, 4, True, "general"),
        ("PART-CONT-25A", "AC Power Contactor 25A", ["contactor", "relay"], 480.0, 10, 3, True, "general"),
        ("PART-VALVE-3W", "3-Way Service Valve", ["service valve", "valve"], 590.0, 7, 3, True, "general"),
        ("PART-REF-THERM", "Refrigerator Thermostat Control", ["fridge thermostat", "thermostat"], 550.0, 9, 3, True, "general"),
        ("PART-WM-PUMP", "Washing Machine Drain Pump", ["drain pump", "water pump", "pump"], 980.0, 6, 3, True, "general"),
        ("PART-WM-INLET", "Washing Machine Inlet Valve", ["inlet valve", "solenoid valve"], 620.0, 8, 3, True, "general"),
        ("PART-WM-BELT", "Washing Machine Drive Belt", ["drive belt", "belt", "patta"], 310.0, 12, 4, False, "general"),
    ]
    parts_by_code: dict[str, Part] = {}
    for code, name, aliases, price, qty, reorder, covered, comp_type in part_specs:
        part = db.scalar(select(Part).where(Part.part_code == code))
        if not part:
            part = Part(
                part_code=code,
                name=name,
                aliases=aliases,
                unit_price=price,
                stock_qty=qty,
                reorder_level=reorder,
                covered_under_warranty=covered,
                component_type=comp_type,
            )
            db.add(part)
            db.flush()
        parts_by_code[code] = part

    # 6. Policies
    policy_specs = [
        ("max_discount_pct_engineer", 10, "Maximum discount percentage a field engineer can approve alone"),
        ("max_discount_pct_manager", 25, "Maximum discount percentage a service manager can approve"),
        ("goodwill_requires_approval", True, "Whether goodwill claims always require manager approval"),
        ("repeat_visit_window_days", 30, "Lookback days for duplicate/repeat visit detection"),
        ("default_paid_labour_charge", 650, "Standard labour charge in INR for paid field repairs"),
        ("warranty_exclusions", ["physical damage", "unauthorised repair", "unauthorized repair", "voltage damage"], "Issues that void manufacturer warranty"),
    ]
    for key, val, desc in policy_specs:
        if not db.scalar(select(Policy).where(Policy.key == key)):
            db.add(Policy(key=key, value=val, description=desc, version=1, updated_by=admin.id))

    # 7. Document Requirements
    for jt_key, cfg in DEFAULT_DOC_REQUIREMENTS.items():
        if not db.scalar(select(DocumentRequirement).where(DocumentRequirement.job_type_key == jt_key)):
            db.add(
                DocumentRequirement(
                    job_type_key=jt_key,
                    required_doc_types=cfg["required_doc_types"],
                    required_fields=cfg["required_fields"],
                    description=cfg["description"],
                )
            )

    # 8. Agent Config
    existing_cfg = db.scalar(select(AgentConfig).order_by(AgentConfig.version.asc()).limit(1))
    if not existing_cfg:
        db.add(
            AgentConfig(
                persona_name="Gayatri",
                voice_name="Kore",
                languages_enabled=["Hinglish", "Hindi", "English", "Marathi", "Tamil"],
                system_prompt_extra="",
                confidence_threshold=0.75,
                always_require_readback=True,
                enabled_tools=[
                    "find_customer",
                    "get_assets_for_customer",
                    "find_part",
                    "check_warranty",
                    "find_duplicate_job",
                    "search_knowledge",
                    "update_job_draft",
                    "request_document",
                    "check_stock",
                    "propose_job_close",
                    "confirm_job_close",
                    "request_approval",
                    "undo_last_action",
                    "schedule_followup",
                ],
                greeting_style="warm_hinglish",
                updated_by=admin.id,
                version=1,
            )
        )

    # 9. Knowledge Documents (load from backend/seed_data/knowledge/*.md)
    knowledge_meta = {
        "warranty_policy.md": ("CoolBreeze Warranty Policy", "warranty_policy"),
        "claim_submission_rules.md": ("OEM Claim Submission Rules", "claim_rules"),
        "compressor_replacement_sop.md": ("Compressor Replacement SOP", "sop"),
        "split_ac_troubleshooting_guide.md": ("Split AC Troubleshooting Guide", "manual"),
        "discount_and_goodwill_policy.md": ("Discount & Goodwill Approval Policy", "warranty_policy"),
        "safety_checklist.md": ("Field Safety & Customer Etiquette Checklist", "sop"),
    }
    if KNOWLEDGE_DIR.exists():
        for md_file in sorted(KNOWLEDGE_DIR.glob("*.md")):
            title, src_type = knowledge_meta.get(md_file.name, (md_file.stem.replace("_", " ").title(), "manual"))
            existing_doc = db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.title == title))
            if not existing_doc:
                doc = KnowledgeDocument(
                    title=title,
                    source_type=src_type,
                    file_path=str(md_file),
                    status="indexed",
                    uploaded_by=admin.id,
                )
                db.add(doc)
                db.flush()
                raw_text = md_file.read_text(encoding="utf-8")
                # Chunk by double-newline sections (~500-900 chars)
                paragraphs = [p.strip() for p in raw_text.split("\n\n") if p.strip()]
                chunks: list[str] = []
                buf = ""
                for p in paragraphs:
                    if len(buf) + len(p) + 2 <= 750:
                        buf = f"{buf}\n\n{p}".strip()
                    else:
                        if buf:
                            chunks.append(buf)
                        buf = p
                if buf:
                    chunks.append(buf)
                for idx, chunk_text in enumerate(chunks):
                    db.add(
                        KnowledgeChunk(
                            document_id=doc.id,
                            chunk_index=idx,
                            text=chunk_text,
                            embedding=_deterministic_embedding(chunk_text),
                            meta={"title": title, "source_type": src_type, "file": md_file.name},
                        )
                    )

    # 10. Historical seeded jobs + today's assigned jobs (idempotent check via job_number)
    if not db.scalar(select(Job).where(Job.job_number == "JOB-SEED-001")):
        seeded_specs = [
            # Recent job for Anita Verma 5 days ago -> triggers duplicate / repeat-visit detection
            (
                "JOB-SEED-001", sameer.id, customers_by_phone["9811100004"].id,
                assets_by_serial["CBAC2025041505"].id, "closed",
                "Split AC low cooling and ice formation on evaporator",
                "Cleaned indoor coil filter and topped up R32 refrigerant",
                "in_warranty", "warranty_claim", 650.0, 1600.0, 0.0, 0.0, "Hinglish",
                now - timedelta(days=5, hours=2), now - timedelta(days=5, hours=1), True, 0,
                [("PART-GAS-R32", 1, 1600.0)],
            ),
            # Historical paid job for Kavita Reddy
            (
                "JOB-SEED-002", sameer.id, customers_by_phone["9811100009"].id,
                assets_by_serial["CBAC2020091210"].id, "closed",
                "Outdoor unit not starting, humming noise",
                "Replaced weak 35uF run capacitor and tested amps",
                "out_of_warranty", "paid", 650.0, 350.0, 0.0, 1000.0, "Hinglish",
                now - timedelta(days=12, hours=3), now - timedelta(days=12, hours=2), True, 1,
                [("PART-CAP-35", 1, 350.0)],
            ),
            # Historical warranty PCB job for Meena Iyer
            (
                "JOB-SEED-003", imran.id, customers_by_phone["9811100007"].id,
                assets_by_serial["CBWM2025052008"].id, "closed",
                "Washing machine E1 board failure",
                "Replaced inverter control PCB under warranty",
                "in_warranty", "warranty_claim", 650.0, 2850.0, 0.0, 0.0, "Tamil",
                now - timedelta(days=8, hours=4), now - timedelta(days=8, hours=3), True, 0,
                [("PART-PCB-INV", 1, 2850.0)],
            ),
            # Historical AMC visit for Suresh Nair
            (
                "JOB-SEED-004", imran.id, customers_by_phone["9811100005"].id,
                assets_by_serial["CBAC2022061206"].id, "closed",
                "Quarterly AMC preventive servicing and drain flush",
                "Jet-washed condenser coil and flushed drain line",
                "amc", "amc", 0.0, 0.0, 0.0, 0.0, "Tamil",
                now - timedelta(days=3, hours=5), now - timedelta(days=3, hours=4), True, 0,
                [],
            ),
            # Historical closed_pending_approval for Ravi Patil (18% discount)
            (
                "JOB-SEED-005", ravi.id, customers_by_phone["9811100006"].id,
                assets_by_serial["CBRF2024021007"].id, "closed_pending_approval",
                "Refrigerator cooling weak, thermostat erratic",
                "Replaced refrigerator thermostat control",
                "out_of_warranty", "paid", 650.0, 550.0, 18.0, 984.0, "Marathi",
                now - timedelta(hours=3), now - timedelta(hours=2), True, 1,
                [("PART-REF-THERM", 1, 550.0)],
            ),
            # Older closed jobs for 30-day charts
            (
                "JOB-SEED-006", ravi.id, customers_by_phone["9811100010"].id,
                assets_by_serial["CBWA2023071511"].id, "closed",
                "Window AC fan motor jammed",
                "Replaced outdoor condenser fan motor",
                "out_of_warranty", "paid", 650.0, 1450.0, 5.0, 1995.0, "Marathi",
                now - timedelta(days=18), now - timedelta(days=18) + timedelta(minutes=45), True, 1,
                [("PART-FAN-ODU", 1, 1450.0)],
            ),
            (
                "JOB-SEED-007", sameer.id, customers_by_phone["9811100017"].id,
                assets_by_serial["CBAC2021081518"].id, "closed",
                "Gas leakage at flare nut and cooling drop",
                "Replaced brass flare nut and refilled R32 gas",
                "out_of_warranty", "paid", 650.0, 1740.0, 0.0, 2390.0, "Hinglish",
                now - timedelta(days=22), now - timedelta(days=22) + timedelta(minutes=50), True, 0,
                [("PART-FLARE-12", 1, 140.0), ("PART-GAS-R32", 1, 1600.0)],
            ),
            # Today's assigned open draft jobs for Sameer (shown in "Today's jobs" on mobile Home)
            (
                "JOB-TODAY-101", sameer.id, customers_by_phone["9811100001"].id,
                assets_by_serial["CBAC2020031501"].id, "draft",
                "Split AC compressor not cooling",
                "",
                None, None, 0.0, 0.0, 0.0, 0.0, "Hinglish",
                now - timedelta(minutes=25), None, False, 0,
                [],
            ),
            (
                "JOB-TODAY-102", sameer.id, customers_by_phone["9811100002"].id,
                assets_by_serial["CBAC2024081002"].id, "draft",
                "Outdoor compressor tripping on overload",
                "",
                None, None, 0.0, 0.0, 0.0, 0.0, "Hinglish",
                now - timedelta(minutes=10), None, False, 0,
                [],
            ),
        ]

        created_jobs: dict[str, Job] = {}
        for (
            jnum, eng_id, cust_id, ast_id, status, issue, res, w_dec, b_type,
            labour, p_tot, disc, tot, lang, st_at, cl_at, c_ready, err_cnt, j_parts
        ) in seeded_specs:
            job = Job(
                job_number=jnum,
                engineer_id=eng_id,
                customer_id=cust_id,
                asset_id=ast_id,
                status=status,
                issue_description=issue,
                resolution=res,
                warranty_decision=w_dec,
                billing_type=b_type,
                labour_charge=labour,
                parts_total=p_tot,
                discount_pct=disc,
                total_amount=tot,
                language_used=lang,
                started_at=st_at,
                closed_at=cl_at,
                claim_ready=c_ready,
                errors_caught_count=err_cnt,
                is_seeded=True,
            )
            db.add(job)
            db.flush()
            created_jobs[jnum] = job
            for p_code, qty, price in j_parts:
                db.add(
                    JobPart(
                        job_id=job.id,
                        part_id=parts_by_code[p_code].id,
                        qty=qty,
                        unit_price=price,
                    )
                )

        # Seeded VoiceSession + Transcript + AgentActions + Pending Approval for Ravi
        vs = VoiceSession(
            engineer_id=ravi.id,
            job_id=created_jobs["JOB-SEED-005"].id,
            language_detected="Marathi",
            started_at=now - timedelta(hours=3),
            ended_at=now - timedelta(hours=2, minutes=58),
            turns=5,
            interruptions_count=1,
            corrections_count=1,
            avg_response_latency_ms=820.0,
            p95_latency_ms=1120.0,
            token_count=1450,
            estimated_cost_inr=2.45,
        )
        db.add(vs)
        db.flush()
        created_jobs["JOB-SEED-005"].voice_session_id = vs.id

        db.add_all([
            Transcript(session_id=vs.id, speaker="engineer", text="Deepak Joshi yancha fridge thermostat badalla, 18% discount dya."),
            Transcript(session_id=vs.id, speaker="agent", text="Warranty sampli aahe, paid bill hoil. 18% discount sathi manager Priya yanchi approval lagel."),
            AgentAction(
                job_id=created_jobs["JOB-SEED-005"].id,
                session_id=vs.id,
                actor="agent",
                action_type="check_warranty",
                input={"asset_id": assets_by_serial["CBRF2024021007"].id},
                output={"status": "out_of_warranty", "expiry_date": "2025-02-10"},
                status="done",
                duration_ms=42,
            ),
            AgentAction(
                job_id=created_jobs["JOB-SEED-005"].id,
                session_id=vs.id,
                actor="agent",
                action_type="request_approval",
                input={"type": "discount", "requested_value": "18%"},
                output={"status": "pending", "approver": "Priya Nair"},
                status="done",
                duration_ms=35,
            ),
            Approval(
                job_id=created_jobs["JOB-SEED-005"].id,
                requested_by=ravi.id,
                approver_id=priya.id,
                type="discount",
                reason="Loyal customer requested 18% discount (engineer limit 10%)",
                requested_value="18%",
                status="pending",
                requested_at=now - timedelta(hours=2),
            ),
            DailySummary(
                date=today - timedelta(days=1),
                scope="team",
                text="Team closed 1 seeded claim-ready job yesterday across 1 active warranty visit with zero rejected claims.",
                metrics={"jobs_closed": 1, "claim_ready_pct": 100.0, "errors_caught": 0},
            ),
        ])

    db.commit()
    return {"status": "seeded", "company": settings.company_name}


if __name__ == "__main__":
    init_db()
    with SessionLocal() as session:
        result = seed_database(session)
        print(result)
