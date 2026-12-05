"""Mock ERP Inventory service: stock checks, transactional deduction, restore, and reorder suggestions."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.domain.rules import check_stock
from app.models import AgentAction, Part


def deduct_parts_for_job(
    db: Session,
    job_id: int,
    part_items: list[dict[str, Any]],
    session_id: int | None = None,
) -> dict[str, Any]:
    """Atomically deduct part stock and emit [MOCK ERP] reorder suggestions if threshold reached."""
    deducted: list[dict[str, Any]] = []
    reorder_suggestions: list[dict[str, Any]] = []

    for item in part_items:
        part_id = int(item["part_id"])
        qty = int(item.get("qty", 1))
        part = db.get(Part, part_id)
        if not part:
            raise ValueError(f"Part {part_id} not found")
        stock_info = check_stock(part, qty)
        if not stock_info["available"]:
            raise ValueError(f"Insufficient stock for {part.name}: {stock_info['reason']}")

        part.stock_qty -= qty
        deducted.append(
            {
                "part_id": part.id,
                "part_code": part.part_code,
                "name": part.name,
                "qty": qty,
                "remaining_stock": part.stock_qty,
                "mock_erp": True,
            }
        )

        if part.stock_qty <= part.reorder_level:
            suggestion = {
                "part_id": part.id,
                "part_code": part.part_code,
                "part_name": part.name,
                "remaining_stock": part.stock_qty,
                "reorder_level": part.reorder_level,
                "suggested_order_qty": max(5, part.reorder_level * 2),
                "mock_erp_note": "Mock ERP purchase request suggestion (no external PO created).",
            }
            reorder_suggestions.append(suggestion)
            db.add(
                AgentAction(
                    job_id=job_id,
                    session_id=session_id,
                    actor="system",
                    action_type="reorder_suggestion",
                    input={"part_id": part.id, "part_code": part.part_code},
                    output=suggestion,
                    status="done",
                    duration_ms=2,
                )
            )

    db.flush()
    return {"deducted": deducted, "reorder_suggestions": reorder_suggestions}


def restore_parts_for_job(
    db: Session,
    job_id: int,
    part_items: list[dict[str, Any]],
    session_id: int | None = None,
) -> list[dict[str, Any]]:
    """Restore stock on undo_last_action."""
    restored: list[dict[str, Any]] = []
    for item in part_items:
        part = db.get(Part, int(item["part_id"]))
        if part:
            qty = int(item.get("qty", 1))
            part.stock_qty += qty
            restored.append({"part_id": part.id, "part_code": part.part_code, "restored_qty": qty, "stock_qty": part.stock_qty})
    if restored:
        db.add(
            AgentAction(
                job_id=job_id,
                session_id=session_id,
                actor="system",
                action_type="inventory_restored",
                input={"job_id": job_id},
                output={"restored": restored, "mock_erp": True},
                status="done",
                duration_ms=2,
            )
        )
    db.flush()
    return restored

