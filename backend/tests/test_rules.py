"""Unit tests for deterministic domain rules (Section 7: 25+ tests)."""

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

from app.domain.rules import (
    JobDraftState,
    add_months,
    check_discount,
    check_stock,
    check_warranty,
    compute_totals,
    find_duplicate_job,
    infer_job_type_key,
    missing_requirements,
    required_documents,
)


def _make_asset(
    purchase_date=date(2024, 1, 15),
    warranty_end=date(2025, 1, 15),
    amc_active=False,
    amc_end=None,
    warranty_months_compressor=60,
    component_warranties=None,
):
    product = SimpleNamespace(
        category="Split AC",
        model="CB-SAC-15T-INV",
        warranty_months_product=12,
        warranty_months_compressor=warranty_months_compressor,
        component_warranties=component_warranties if component_warranties is not None else {"compressor": 60, "pcb": 24},
    )
    return SimpleNamespace(
        id=1,
        purchase_date=purchase_date,
        warranty_start=purchase_date,
        warranty_end=warranty_end,
        amc_active=amc_active,
        amc_end=amc_end,
        product=product,
    )


# --- 1. check_warranty boundary & exclusion tests ---

def test_warranty_in_warranty_before_expiry():
    asset = _make_asset(purchase_date=date(2026, 1, 1), warranty_end=date(2027, 1, 1))
    res = check_warranty(asset, visit_date=date(2026, 12, 31))
    assert res["status"] == "in_warranty"
    assert res["covered_component"] is True


def test_warranty_exactly_on_expiry_date_is_in_warranty():
    asset = _make_asset(purchase_date=date(2026, 1, 1), warranty_end=date(2026, 12, 5))
    res = check_warranty(asset, visit_date=date(2026, 12, 5))
    assert res["status"] == "in_warranty"
    assert res["expiry_date"] == "2026-12-05"


def test_warranty_expired_by_one_day_is_out_of_warranty():
    asset = _make_asset(purchase_date=date(2025, 12, 4), warranty_end=date(2026, 12, 4))
    res = check_warranty(asset, visit_date=date(2026, 12, 5))
    assert res["status"] == "out_of_warranty"
    assert "expired" in res["reason"].lower()


def test_gupta_ji_compressor_expired_in_march():
    asset = _make_asset(purchase_date=date(2021, 3, 31), warranty_end=date(2026, 3, 31))
    part = SimpleNamespace(name="Inverter Compressor 1.5T", covered_under_warranty=True, component_type="compressor")
    res = check_warranty(asset, part, visit_date=date(2026, 12, 5))
    assert res["status"] == "out_of_warranty"
    assert res["expiry_date"] == "2026-03-31"


def test_deshmukh_compressor_in_component_warranty_after_unit_warranty_expired():
    asset = _make_asset(purchase_date=date(2024, 8, 10), warranty_end=date(2025, 8, 10))
    part = SimpleNamespace(name="Inverter Compressor 1.5T", covered_under_warranty=True, component_type="compressor")
    res = check_warranty(asset, part, visit_date=date(2026, 12, 5))
    assert res["status"] == "in_warranty"
    assert res["expiry_date"] == "2029-08-10"


def test_non_covered_part_remote_is_out_of_warranty():
    asset = _make_asset(purchase_date=date(2026, 6, 1), warranty_end=date(2027, 6, 1))
    part = SimpleNamespace(name="Universal AC Remote", covered_under_warranty=False, component_type="general")
    res = check_warranty(asset, part, visit_date=date(2026, 12, 5))
    assert res["status"] == "out_of_warranty"
    assert res["covered_component"] is False


def test_warranty_exclusion_physical_damage_voids_warranty():
    asset = _make_asset(purchase_date=date(2026, 6, 1), warranty_end=date(2027, 6, 1))
    res = check_warranty(
        asset,
        visit_date=date(2026, 12, 5),
        issue_description="Outdoor coil dented due to physical damage during shifting",
    )
    assert res["status"] == "out_of_warranty"
    assert res["excluded"] is True


def test_warranty_exclusion_voltage_damage_voids_warranty():
    asset = _make_asset(purchase_date=date(2026, 6, 1), warranty_end=date(2027, 6, 1))
    res = check_warranty(
        asset,
        visit_date=date(2026, 12, 5),
        issue_description="PCB burnt due to voltage damage",
    )
    assert res["status"] == "out_of_warranty"
    assert res["excluded"] is True


def test_warranty_active_amc_returns_amc():
    asset = _make_asset(
        purchase_date=date(2022, 6, 12),
        warranty_end=date(2023, 6, 12),
        amc_active=True,
        amc_end=date(2027, 6, 30),
    )
    res = check_warranty(asset, visit_date=date(2026, 12, 5))
    assert res["status"] == "amc"
    assert res["expiry_date"] == "2027-06-30"


def test_warranty_expired_amc_falls_back_to_out_of_warranty():
    asset = _make_asset(
        purchase_date=date(2022, 6, 12),
        warranty_end=date(2023, 6, 12),
        amc_active=True,
        amc_end=date(2026, 11, 30),
    )
    res = check_warranty(asset, visit_date=date(2026, 12, 5))
    assert res["status"] == "out_of_warranty"


def test_add_months_leap_year_clamping():
    assert add_months(date(2024, 2, 29), 12) == date(2025, 2, 28)


# --- 2. find_duplicate_job tests ---

def test_duplicate_job_detected_within_window():
    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    existing = [
        SimpleNamespace(
            id=10,
            job_number="JOB-010",
            customer_id=4,
            asset_id=4,
            status="draft",
            issue_description="Split AC low cooling and ice formation",
            started_at=now - timedelta(days=2),
        )
    ]
    res = find_duplicate_job(4, 4, "AC low cooling ice on coil", window_days=30, existing_jobs=existing, reference_time=now)
    assert res["found"] is True
    assert res["is_duplicate"] is True
    assert res["matched_job_number"] == "JOB-010"


def test_repeat_visit_on_closed_job_flagged_not_duplicate_draft():
    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    existing = [
        SimpleNamespace(
            id=10,
            job_number="JOB-010",
            customer_id=4,
            asset_id=4,
            status="closed",
            issue_description="Water dripping inside room",
            started_at=now - timedelta(days=5),
        )
    ]
    res = find_duplicate_job(4, 4, "Compressor tripping", window_days=30, existing_jobs=existing, reference_time=now)
    assert res["found"] is True
    assert res["is_repeat_visit"] is True
    assert res["is_duplicate"] is False


def test_job_outside_window_not_flagged():
    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    existing = [
        SimpleNamespace(
            id=10,
            job_number="JOB-010",
            customer_id=4,
            asset_id=4,
            status="closed",
            issue_description="Low cooling",
            started_at=now - timedelta(days=45),
        )
    ]
    res = find_duplicate_job(4, 4, "Low cooling", window_days=30, existing_jobs=existing, reference_time=now)
    assert res["found"] is False


def test_cancelled_job_ignored_in_duplicate_check():
    now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
    existing = [
        SimpleNamespace(
            id=10,
            job_number="JOB-010",
            customer_id=4,
            asset_id=4,
            status="cancelled",
            issue_description="Low cooling",
            started_at=now - timedelta(days=1),
        )
    ]
    res = find_duplicate_job(4, 4, "Low cooling", window_days=30, existing_jobs=existing, reference_time=now)
    assert res["found"] is False


# --- 3. required_documents & missing_requirements tests ---

def test_required_documents_warranty_compressor():
    reqs = required_documents("warranty_compressor_replacement", "warranty_claim")
    assert "serial_plate_photo" in reqs["required_doc_types"]
    assert "faulty_part_photo" in reqs["required_doc_types"]
    assert "customer_signoff" in reqs["required_doc_types"]
    assert "old_part_serial" in reqs["required_fields"]
    assert "new_part_serial" in reqs["required_fields"]


def test_infer_job_type_key_warranty_pcb():
    key = infer_job_type_key("warranty_claim", [{"name": "Inverter Main PCB Board", "component_type": "pcb"}])
    assert key == "warranty_pcb_replacement"


def test_missing_requirements_reports_missing_docs_and_serials():
    draft = JobDraftState(
        customer_id=2,
        asset_id=2,
        issue_description="Compressor dead",
        resolution="Replaced compressor",
        billing_type="warranty_claim",
        parts=[{"name": "Inverter Compressor 1.5T", "component_type": "compressor", "qty": 1, "unit_price": 4200}],
        uploaded_doc_types=["serial_plate_photo"],
    )
    missing = missing_requirements(draft)
    assert missing["is_complete"] is False
    assert "faulty_part_photo" in missing["missing_docs"]
    assert "customer_signoff" in missing["missing_docs"]
    assert "old_part_serial" in missing["missing_fields"]
    assert "new_part_serial" in missing["missing_fields"]


def test_missing_requirements_complete_paid_repair():
    draft = JobDraftState(
        customer_id=1,
        asset_id=1,
        issue_description="Cooling stopped",
        resolution="Replaced capacitor",
        billing_type="paid",
        parts=[{"name": "Run Capacitor 35uF", "component_type": "general", "qty": 1, "unit_price": 350}],
        uploaded_doc_types=["customer_signoff"],
    )
    missing = missing_requirements(draft)
    assert missing["is_complete"] is True
    assert missing["missing_docs"] == []
    assert missing["missing_fields"] == []


# --- 4. check_discount tests ---

def test_discount_within_engineer_limit_allowed():
    user = SimpleNamespace(role="engineer", discount_limit_pct=None)
    res = check_discount({"discount_pct": 10.0}, user, policy_max_engineer=10.0)
    assert res["valid"] is True
    assert res["allowed_without_approval"] is True
    assert res["needs_approval"] is False


def test_discount_above_engineer_limit_needs_approval():
    user = SimpleNamespace(role="engineer", discount_limit_pct=None)
    res = check_discount({"discount_pct": 15.0}, user, policy_max_engineer=10.0)
    assert res["valid"] is True
    assert res["allowed_without_approval"] is False
    assert res["needs_approval"] is True


def test_discount_user_override_limit_respected():
    user = SimpleNamespace(role="engineer", discount_limit_pct=15.0)
    res = check_discount({"discount_pct": 15.0}, user, policy_max_engineer=10.0)
    assert res["allowed_without_approval"] is True


def test_discount_negative_is_invalid():
    user = SimpleNamespace(role="engineer", discount_limit_pct=None)
    res = check_discount({"discount_pct": -5.0}, user)
    assert res["valid"] is False


# --- 5. check_stock tests ---

def test_stock_available_and_above_reorder():
    part = SimpleNamespace(stock_qty=12, reorder_level=4)
    res = check_stock(part, 1)
    assert res["available"] is True
    assert res["remaining_after"] == 11
    assert res["below_reorder_level"] is False


def test_stock_hits_reorder_level_flags_reorder():
    part = SimpleNamespace(stock_qty=6, reorder_level=5)
    res = check_stock(part, 1)
    assert res["available"] is True
    assert res["remaining_after"] == 5
    assert res["below_reorder_level"] is True


def test_stock_insufficient_returns_unavailable():
    part = SimpleNamespace(stock_qty=2, reorder_level=3)
    res = check_stock(part, 4)
    assert res["available"] is False
    assert res["remaining_after"] == 2


def test_stock_zero_qty_invalid():
    part = SimpleNamespace(stock_qty=5, reorder_level=2)
    res = check_stock(part, 0)
    assert res["valid"] is False
    assert res["available"] is False


# --- 6. compute_totals tests ---

def test_compute_totals_paid_with_discount():
    draft = {
        "billing_type": "paid",
        "parts": [{"qty": 1, "unit_price": 4200.0}, {"qty": 1, "unit_price": 350.0}],
        "labour_charge": 650.0,
        "discount_pct": 10.0,
    }
    totals = compute_totals(draft)
    assert totals["parts_total"] == 4550.0
    assert totals["labour_charge"] == 650.0
    assert totals["gross_total"] == 5200.0
    assert totals["discount_amount"] == 520.0
    assert totals["total_amount"] == 4680.0
    assert totals["customer_payable"] == 4680.0
    assert totals["oem_claim_amount"] == 0.0


def test_compute_totals_warranty_claim_charges_customer_zero():
    draft = {
        "billing_type": "warranty_claim",
        "parts": [{"qty": 1, "unit_price": 4200.0}],
        "labour_charge": 650.0,
        "discount_pct": 15.0,
    }
    totals = compute_totals(draft)
    assert totals["customer_payable"] == 0.0
    assert totals["total_amount"] == 0.0
    assert totals["oem_claim_amount"] == 4850.0


def test_compute_totals_amc_charges_customer_zero():
    draft = {
        "billing_type": "amc",
        "parts": [],
        "labour_charge": 650.0,
    }
    totals = compute_totals(draft)
    assert totals["customer_payable"] == 0.0
    assert totals["labour_charge"] == 0.0
    assert totals["oem_claim_amount"] == 0.0

