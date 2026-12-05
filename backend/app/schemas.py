"""Pydantic schemas for request/response validation."""

from datetime import datetime
from typing import Any, Optional
from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    identifier: str = Field(..., min_length=3, description="Email or phone number")
    secret: str = Field(..., min_length=4, description="Password or 4-6 digit PIN")


class UserOut(BaseModel):
    id: int
    name: str
    email: Optional[str] = None
    phone: Optional[str] = None
    role: str
    preferred_language: str
    manager_id: Optional[int] = None
    active: bool
    discount_limit_pct: Optional[float] = None

    model_config = {"from_attributes": True}


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class JobPartOut(BaseModel):
    id: int
    part_id: int
    part_code: str = ""
    part_name: str = ""
    qty: int
    unit_price: float
    serial_number_of_old_part: Optional[str] = None
    serial_number_of_new_part: Optional[str] = None


class JobDocumentOut(BaseModel):
    id: int
    doc_type: str
    file_path: str
    extracted_data: dict[str, Any] = Field(default_factory=dict)
    verified: bool
    uploaded_at: datetime

    model_config = {"from_attributes": True}


class JobSummaryOut(BaseModel):
    id: int
    job_number: str
    engineer_id: int
    engineer_name: str = ""
    customer_id: int
    customer_name: str = ""
    customer_address: str = ""
    customer_phone: str = ""
    asset_id: int
    asset_serial: str = ""
    product_model: str = ""
    status: str
    issue_description: str
    resolution: str
    warranty_decision: Optional[str] = None
    billing_type: Optional[str] = None
    labour_charge: float
    parts_total: float
    discount_pct: float
    total_amount: float
    language_used: str
    started_at: datetime
    closed_at: Optional[datetime] = None
    claim_ready: bool
    errors_caught_count: int
    is_seeded: bool = False


class StartJobRequest(BaseModel):
    customer_id: int
    asset_id: Optional[int] = None
    issue_description: str = ""
    language_used: str = "Hinglish"


class ApprovalDecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(approved|rejected)$")
    note: str = ""


class ApprovalOut(BaseModel):
    id: int
    job_id: int
    job_number: str = ""
    customer_name: str = ""
    requested_by: int
    requester_name: str = ""
    approver_id: Optional[int] = None
    type: str
    reason: str
    requested_value: str
    status: str
    decision_note: Optional[str] = None
    requested_at: datetime
    decided_at: Optional[datetime] = None


class TextAgentTurnRequest(BaseModel):
    text: str = Field(..., min_length=1)
    job_id: Optional[int] = None
    session_id: Optional[int] = None
    customer_id: Optional[int] = None
    language_hint: Optional[str] = None
