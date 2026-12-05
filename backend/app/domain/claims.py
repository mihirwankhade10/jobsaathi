"""Mock OEM Claim & Customer Invoice service."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.models import AgentAction, Job


def generate_claim_or_invoice_record(
    db: Session,
    job: Job,
    totals: dict[str, float],
    session_id: int | None = None,
) -> dict[str, Any]:
    """Create a structured mock ERP claim or customer invoice action row."""
    if job.billing_type == "warranty_claim":
        record = {
            "record_type": "oem_warranty_claim",
            "claim_ref": f"CLM-{job.job_number}",
            "job_number": job.job_number,
            "claim_amount_inr": totals["oem_claim_amount"],
            "claim_ready": job.claim_ready,
            "status": "submitted_mock" if job.status == "closed" else "held_pending_approval",
            "mock_system": "MOCK OEM CLAIMS PORTAL",
        }
        action_type = "raise_warranty_claim"
    elif job.billing_type == "amc":
        record = {
            "record_type": "amc_service_slip",
            "slip_ref": f"AMC-{job.job_number}",
            "job_number": job.job_number,
            "customer_payable_inr": 0.0,
            "status": "recorded_mock",
            "mock_system": "MOCK AMC LEDGER",
        }
        action_type = "record_amc_visit"
    else:
        record = {
            "record_type": "customer_invoice",
            "invoice_ref": f"INV-{job.job_number}",
            "job_number": job.job_number,
            "parts_total_inr": totals["parts_total"],
            "labour_charge_inr": totals["labour_charge"],
            "discount_pct": totals["discount_pct"],
            "customer_payable_inr": totals["customer_payable"],
            "status": "issued_mock" if job.status == "closed" else "held_pending_approval",
            "mock_system": "MOCK ERP BILLING",
        }
        action_type = "create_customer_invoice"

    db.add(
        AgentAction(
            job_id=job.id,
            session_id=session_id,
            actor="system",
            action_type=action_type,
            input={"job_id": job.id, "billing_type": job.billing_type},
            output=record,
            status="done",
            duration_ms=3,
        )
    )
    db.flush()
    return record

