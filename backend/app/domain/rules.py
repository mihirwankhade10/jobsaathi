"""Deterministic rules engine for warranty, duplicates, documents, discounts, stock, and totals.

IMPORTANT: The LLM must NEVER decide warranty status, pricing, discount limits,
stock availability, or document requirements. All decisions happen here in pure Python.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher
from typing import Any, Iterable, Optional


DEFAULT_DOC_REQUIREMENTS: dict[str, dict[str, Any]] = {
    "warranty_compressor_replacement": {
        "required_doc_types": ["serial_plate_photo", "faulty_part_photo", "customer_signoff"],
        "required_fields": ["old_part_serial", "new_part_serial", "issue_description", "resolution"],
        "description": "In-warranty compressor replacement requires serial plate photo, faulty part photo, customer sign-off, and old/new part serials.",
    },
    "warranty_pcb_replacement": {
        "required_doc_types": ["serial_plate_photo", "faulty_part_photo"],
        "required_fields": ["issue_description", "resolution"],
        "description": "In-warranty PCB replacement requires serial plate photo and faulty part photo.",
    },
    "warranty_repair": {
        "required_doc_types": ["serial_plate_photo", "customer_signoff"],
        "required_fields": ["issue_description", "resolution"],
        "description": "Standard in-warranty repair requires serial plate photo and customer sign-off.",
    },
    "paid_repair": {
        "required_doc_types": ["customer_signoff"],
        "required_fields": ["issue_description", "resolution"],
        "description": "Paid repair requires customer sign-off.",
    },
    "paid_compressor_replacement": {
        "required_doc_types": ["serial_plate_photo", "customer_signoff"],
        "required_fields": ["issue_description", "resolution"],
        "description": "Paid compressor replacement requires serial plate photo for asset verification and customer sign-off.",
    },
    "amc_service": {
        "required_doc_types": ["customer_signoff"],
        "required_fields": ["issue_description", "resolution"],
        "description": "AMC visit requires customer sign-off.",
    },
}


def add_months(start_date: date, months: int) -> date:
    """Add calendar months to a date, clamping day to the end of the target month."""
    total_months = start_date.month - 1 + months
    year = start_date.year + total_months // 12
    month = total_months % 12 + 1
    max_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(start_date.day, max_day))


def _get_attr(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def check_warranty(
    asset: Any,
    part_or_component: Any = None,
    visit_date: Optional[date] = None,
    exclusions: Optional[list[str]] = None,
    issue_description: str = "",
) -> dict[str, Any]:
    """Deterministically evaluate warranty/AMC status for an asset and optional part/component.

    Args:
        asset: Asset ORM object or dict with warranty_end, purchase_date, amc_active, amc_end, product.
        part_or_component: Part ORM object, dict, or component name string (e.g. 'compressor').
        visit_date: Date of the service visit (defaults to today).
        exclusions: Policy warranty exclusion phrases (e.g. ['physical damage', 'voltage damage']).
        issue_description: Reported fault description checked against exclusions.
    """
    visit_date = visit_date or date.today()
    exclusions_list = exclusions if exclusions is not None else [
        "physical damage",
        "unauthorised repair",
        "unauthorized repair",
        "voltage damage",
    ]

    issue_lower = (issue_description or "").lower()
    for excl in exclusions_list:
        excl_norm = excl.strip().lower()
        if excl_norm and excl_norm in issue_lower:
            warranty_end = _get_attr(asset, "warranty_end")
            return {
                "status": "out_of_warranty",
                "reason": f"Warranty excluded due to '{excl}' in reported issue.",
                "expiry_date": warranty_end.isoformat() if isinstance(warranty_end, date) else str(warranty_end or ""),
                "covered_component": False,
                "excluded": True,
            }

    # Determine part coverage & component type
    covered_component = True
    component_type: Optional[str] = None
    if isinstance(part_or_component, str):
        comp = part_or_component.strip().lower()
        component_type = comp or None
        if comp in {"remote", "filter", "drain pipe", "plastic", "consumable"}:
            covered_component = False
    elif part_or_component is not None:
        covered_component = bool(_get_attr(part_or_component, "covered_under_warranty", True))
        component_type = _get_attr(part_or_component, "component_type")
        if not component_type:
            part_name = str(_get_attr(part_or_component, "name", "")).lower()
            if "compressor" in part_name:
                component_type = "compressor"
            elif "pcb" in part_name or "control board" in part_name:
                component_type = "pcb"

    if not covered_component:
        warranty_end = _get_attr(asset, "warranty_end")
        return {
            "status": "out_of_warranty",
            "reason": "Selected part/accessory is not covered under manufacturer warranty.",
            "expiry_date": warranty_end.isoformat() if isinstance(warranty_end, date) else str(warranty_end or ""),
            "covered_component": False,
            "excluded": False,
        }

    # Check active AMC
    amc_active = bool(_get_attr(asset, "amc_active", False))
    amc_end = _get_attr(asset, "amc_end")
    if amc_active and isinstance(amc_end, date) and visit_date <= amc_end:
        return {
            "status": "amc",
            "reason": f"Customer has an active AMC valid until {amc_end.isoformat()}.",
            "expiry_date": amc_end.isoformat(),
            "covered_component": True,
            "excluded": False,
        }

    base_expiry: Optional[date] = _get_attr(asset, "warranty_end")
    purchase_date: Optional[date] = _get_attr(asset, "purchase_date")
    product = _get_attr(asset, "product")

    effective_expiry = base_expiry
    reason_scope = "Product warranty"

    if component_type and product is not None:
        comp_lower = component_type.lower()
        comp_warranties = _get_attr(product, "component_warranties", {}) or {}
        comp_months = comp_warranties.get(comp_lower)
        if comp_months is None and comp_lower == "compressor":
            comp_months = _get_attr(product, "warranty_months_compressor")
        if comp_months and isinstance(purchase_date, date):
            comp_expiry = add_months(purchase_date, int(comp_months))
            if effective_expiry is None or comp_expiry > effective_expiry:
                effective_expiry = comp_expiry
                reason_scope = f"{comp_lower.capitalize()} component warranty"

    if effective_expiry is None:
        return {
            "status": "out_of_warranty",
            "reason": "No warranty expiry date found on asset record.",
            "expiry_date": "",
            "covered_component": covered_component,
            "excluded": False,
        }

    if visit_date <= effective_expiry:
        return {
            "status": "in_warranty",
            "reason": f"{reason_scope} is active until {effective_expiry.isoformat()}.",
            "expiry_date": effective_expiry.isoformat(),
            "covered_component": True,
            "excluded": False,
        }

    return {
        "status": "out_of_warranty",
        "reason": f"{reason_scope} expired on {effective_expiry.isoformat()}.",
        "expiry_date": effective_expiry.isoformat(),
        "covered_component": covered_component,
        "excluded": False,
    }


def _issue_similarity(a: str, b: str) -> float:
    a_norm = " ".join((a or "").lower().split())
    b_norm = " ".join((b or "").lower().split())
    if not a_norm or not b_norm:
        return 0.0
    if a_norm in b_norm or b_norm in a_norm:
        return 1.0
    tokens_a = set(a_norm.split())
    tokens_b = set(b_norm.split())
    jaccard = len(tokens_a & tokens_b) / max(1, len(tokens_a | tokens_b))
    seq = SequenceMatcher(None, a_norm, b_norm).ratio()
    return max(jaccard, seq)


def find_duplicate_job(
    customer_id: int,
    asset_id: int,
    issue: str,
    window_days: int = 30,
    existing_jobs: Iterable[Any] = (),
    reference_time: Optional[datetime] = None,
    current_job_id: Optional[int] = None,
) -> dict[str, Any]:
    """Detect duplicate or repeat-visit jobs on the same customer asset within window_days."""
    now = reference_time or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=window_days)

    matches: list[dict[str, Any]] = []
    for job in existing_jobs:
        jid = _get_attr(job, "id")
        if current_job_id is not None and jid == current_job_id:
            continue
        status = _get_attr(job, "status", "")
        if status == "cancelled":
            continue
        if _get_attr(job, "customer_id") != customer_id or _get_attr(job, "asset_id") != asset_id:
            continue

        started_at = _get_attr(job, "started_at") or _get_attr(job, "created_at")
        if isinstance(started_at, datetime):
            if started_at.tzinfo is None:
                started_at = started_at.replace(tzinfo=timezone.utc)
            if started_at < cutoff:
                continue

        existing_issue = str(_get_attr(job, "issue_description", ""))
        sim = _issue_similarity(issue, existing_issue)
        # Same asset within window_days is at least a repeat visit; high issue similarity is a likely duplicate
        matches.append(
            {
                "job_id": jid,
                "job_number": _get_attr(job, "job_number", ""),
                "status": status,
                "issue_description": existing_issue,
                "started_at": started_at.isoformat() if isinstance(started_at, datetime) else str(started_at or ""),
                "similarity": round(sim, 2),
                "is_same_issue": sim >= 0.45,
            }
        )

    matches.sort(key=lambda m: (m["is_same_issue"], m["similarity"]), reverse=True)
    if not matches:
        return {"found": False, "is_duplicate": False, "is_repeat_visit": False, "matches": []}

    top = matches[0]
    return {
        "found": True,
        "is_duplicate": top["is_same_issue"] and top["status"] in {"draft", "proposed", "confirmed"},
        "is_repeat_visit": True,
        "matches": matches,
        "matched_job_number": top["job_number"],
    }


def infer_job_type_key(billing_type: Optional[str], parts: Iterable[Any] = ()) -> str:
    """Derive a canonical job_type_key from billing_type and replaced parts."""
    btype = (billing_type or "paid").lower()
    part_names = " ".join(
        f"{_get_attr(p, 'name', '')} {_get_attr(p, 'component_type', '')}".lower() for p in parts
    )
    if btype == "amc":
        return "amc_service"
    if btype == "warranty_claim":
        if "compressor" in part_names:
            return "warranty_compressor_replacement"
        if "pcb" in part_names or "control board" in part_names:
            return "warranty_pcb_replacement"
        return "warranty_repair"
    if "compressor" in part_names:
        return "paid_compressor_replacement"
    return "paid_repair"


def required_documents(
    job_type_key: str,
    billing_type: Optional[str] = None,
    requirements_map: Optional[dict[str, dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Return required document types and required fields for a job type."""
    source = requirements_map or DEFAULT_DOC_REQUIREMENTS
    if job_type_key in source:
        rule = source[job_type_key]
        return {
            "job_type_key": job_type_key,
            "required_doc_types": list(rule.get("required_doc_types", [])),
            "required_fields": list(rule.get("required_fields", [])),
            "description": rule.get("description", ""),
        }

    fallback_key = "warranty_repair" if billing_type == "warranty_claim" else (
        "amc_service" if billing_type == "amc" else "paid_repair"
    )
    rule = source.get(fallback_key, DEFAULT_DOC_REQUIREMENTS[fallback_key])
    return {
        "job_type_key": fallback_key,
        "required_doc_types": list(rule.get("required_doc_types", [])),
        "required_fields": list(rule.get("required_fields", [])),
        "description": rule.get("description", ""),
    }


@dataclass
class JobDraftState:
    """Normalized representation of an in-progress job draft for deterministic validation."""

    customer_id: Optional[int] = None
    asset_id: Optional[int] = None
    issue_description: str = ""
    resolution: str = ""
    warranty_decision: Optional[str] = None
    billing_type: Optional[str] = None
    labour_charge: float = 0.0
    discount_pct: float = 0.0
    parts: list[dict[str, Any]] = field(default_factory=list)
    uploaded_doc_types: list[str] = field(default_factory=list)
    verified_doc_types: list[str] = field(default_factory=list)


def missing_requirements(
    job_draft: Any,
    requirements_map: Optional[dict[str, dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Compute exact missing fields and missing documents for a job draft."""
    customer_id = _get_attr(job_draft, "customer_id")
    asset_id = _get_attr(job_draft, "asset_id")
    issue = str(_get_attr(job_draft, "issue_description", "") or "").strip()
    resolution = str(_get_attr(job_draft, "resolution", "") or "").strip()
    billing_type = _get_attr(job_draft, "billing_type")
    parts = list(_get_attr(job_draft, "parts", []) or [])
    uploaded_docs = set(_get_attr(job_draft, "uploaded_doc_types", []) or [])

    missing_fields: list[str] = []
    if not customer_id:
        missing_fields.append("customer_id")
    if not asset_id:
        missing_fields.append("asset_id")
    if not billing_type:
        missing_fields.append("billing_type")

    job_type_key = infer_job_type_key(billing_type, parts)
    reqs = required_documents(job_type_key, billing_type, requirements_map)

    for req_field in reqs["required_fields"]:
        if req_field == "issue_description" and not issue:
            missing_fields.append("issue_description")
        elif req_field == "resolution" and not resolution:
            missing_fields.append("resolution")
        elif req_field == "old_part_serial":
            if parts and not any(
                _get_attr(p, "serial_number_of_old_part") for p in parts
            ):
                missing_fields.append("old_part_serial")
        elif req_field == "new_part_serial":
            if parts and not any(
                _get_attr(p, "serial_number_of_new_part") for p in parts
            ):
                missing_fields.append("new_part_serial")

    missing_docs = [doc for doc in reqs["required_doc_types"] if doc not in uploaded_docs]

    # Deduplicate while preserving order
    missing_fields = list(dict.fromkeys(missing_fields))
    missing_docs = list(dict.fromkeys(missing_docs))

    return {
        "job_type_key": reqs["job_type_key"],
        "required_doc_types": reqs["required_doc_types"],
        "required_fields": reqs["required_fields"],
        "missing_fields": missing_fields,
        "missing_docs": missing_docs,
        "is_complete": len(missing_fields) == 0 and len(missing_docs) == 0,
    }


def check_discount(
    job_draft: Any,
    user: Any,
    policy_max_engineer: float = 10.0,
    policy_max_manager: float = 25.0,
) -> dict[str, Any]:
    """Check if requested discount is within engineer's limit or requires manager approval."""
    requested = float(_get_attr(job_draft, "discount_pct", 0.0) or 0.0)
    if requested < 0:
        return {
            "valid": False,
            "allowed_without_approval": False,
            "needs_approval": False,
            "limit_pct": float(policy_max_engineer),
            "requested_pct": requested,
            "reason": "Discount percentage cannot be negative.",
        }
    if requested > 100:
        return {
            "valid": False,
            "allowed_without_approval": False,
            "needs_approval": False,
            "limit_pct": float(policy_max_engineer),
            "requested_pct": requested,
            "reason": "Discount percentage cannot exceed 100%.",
        }

    role = str(_get_attr(user, "role", "engineer")).lower()
    user_override = _get_attr(user, "discount_limit_pct")
    if user_override is not None:
        limit = float(user_override)
    elif role in {"manager", "admin"}:
        limit = float(policy_max_manager)
    else:
        limit = float(policy_max_engineer)

    needs_approval = requested > limit
    return {
        "valid": True,
        "allowed_without_approval": not needs_approval,
        "needs_approval": needs_approval,
        "limit_pct": limit,
        "requested_pct": requested,
        "reason": (
            f"Requested discount {requested:.1f}% exceeds limit of {limit:.1f}% and needs manager approval."
            if needs_approval
            else f"Discount {requested:.1f}% is within limit ({limit:.1f}%)."
        ),
    }


def check_stock(part: Any, qty: int) -> dict[str, Any]:
    """Evaluate part stock availability and reorder threshold."""
    if qty <= 0:
        return {
            "valid": False,
            "available": False,
            "in_stock": int(_get_attr(part, "stock_qty", 0)),
            "requested": qty,
            "remaining_after": int(_get_attr(part, "stock_qty", 0)),
            "below_reorder_level": False,
            "reorder_level": int(_get_attr(part, "reorder_level", 0)),
            "reason": "Quantity must be greater than zero.",
        }

    in_stock = int(_get_attr(part, "stock_qty", 0))
    reorder_level = int(_get_attr(part, "reorder_level", 0))
    available = in_stock >= qty
    remaining = in_stock - qty if available else in_stock
    below_reorder = remaining <= reorder_level

    return {
        "valid": True,
        "available": available,
        "in_stock": in_stock,
        "requested": qty,
        "remaining_after": remaining,
        "below_reorder_level": below_reorder,
        "reorder_level": reorder_level,
        "reason": (
            "In stock"
            if available and not below_reorder
            else (
                f"In stock, but remaining ({remaining}) is at or below reorder level ({reorder_level})."
                if available
                else f"Insufficient stock: {in_stock} available, {qty} requested."
            )
        ),
    }


def compute_totals(job_draft: Any, default_paid_labour: float = 650.0) -> dict[str, float]:
    """Deterministically compute parts total, labour, discount, customer payable, and OEM claim."""
    parts = list(_get_attr(job_draft, "parts", []) or [])
    parts_total = round(
        sum(float(_get_attr(p, "unit_price", 0.0)) * int(_get_attr(p, "qty", 1)) for p in parts),
        2,
    )
    billing_type = str(_get_attr(job_draft, "billing_type") or "paid").lower()
    raw_labour = _get_attr(job_draft, "labour_charge")
    labour_charge = float(raw_labour) if raw_labour is not None else 0.0
    if billing_type == "paid" and labour_charge == 0.0 and parts:
        labour_charge = float(default_paid_labour)

    discount_pct = float(_get_attr(job_draft, "discount_pct", 0.0) or 0.0)
    gross_total = round(parts_total + labour_charge, 2)

    if billing_type == "warranty_claim":
        return {
            "parts_total": parts_total,
            "labour_charge": labour_charge,
            "gross_total": gross_total,
            "discount_pct": 0.0,
            "discount_amount": 0.0,
            "total_amount": 0.0,
            "customer_payable": 0.0,
            "oem_claim_amount": gross_total,
        }

    if billing_type == "amc":
        return {
            "parts_total": parts_total,
            "labour_charge": 0.0,
            "gross_total": parts_total,
            "discount_pct": 0.0,
            "discount_amount": 0.0,
            "total_amount": 0.0,
            "customer_payable": 0.0,
            "oem_claim_amount": 0.0,
        }

    discount_amount = round(gross_total * (discount_pct / 100.0), 2)
    total_amount = round(max(0.0, gross_total - discount_amount), 2)
    return {
        "parts_total": parts_total,
        "labour_charge": round(labour_charge, 2),
        "gross_total": gross_total,
        "discount_pct": round(discount_pct, 2),
        "discount_amount": discount_amount,
        "total_amount": total_amount,
        "customer_payable": total_amount,
        "oem_claim_amount": 0.0,
    }

