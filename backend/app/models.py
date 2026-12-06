"""SQLAlchemy ORM models for JobSaathi."""

from datetime import date, datetime, timezone
from typing import Any, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class TimestampMixin:
    """Common created_at and updated_at columns for every table."""

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String(160), unique=True, nullable=True, index=True)
    phone: Mapped[Optional[str]] = mapped_column(String(32), unique=True, nullable=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, index=True)  # engineer|manager|admin
    preferred_language: Mapped[str] = mapped_column(String(32), default="Hinglish", nullable=False)
    manager_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    discount_limit_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    manager: Mapped[Optional["User"]] = relationship("User", remote_side=[id])


class Customer(Base, TimestampMixin):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    phone: Mapped[str] = mapped_column(String(32), nullable=False)
    address: Mapped[str] = mapped_column(String(300), nullable=False)
    city: Mapped[str] = mapped_column(String(80), nullable=False)
    preferred_language: Mapped[str] = mapped_column(String(32), default="Hinglish", nullable=False)

    assets: Mapped[list["Asset"]] = relationship("Asset", back_populates="customer", cascade="all, delete-orphan")


class Product(Base, TimestampMixin):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    model: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    warranty_months_product: Mapped[int] = mapped_column(Integer, default=12, nullable=False)
    warranty_months_compressor: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    component_warranties: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class Asset(Base, TimestampMixin):
    __tablename__ = "assets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False)
    serial_number: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    purchase_date: Mapped[date] = mapped_column(Date, nullable=False)
    warranty_start: Mapped[date] = mapped_column(Date, nullable=False)
    warranty_end: Mapped[date] = mapped_column(Date, nullable=False)
    amc_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    amc_end: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    customer: Mapped["Customer"] = relationship("Customer", back_populates="assets")
    product: Mapped["Product"] = relationship("Product")


class Part(Base, TimestampMixin):
    __tablename__ = "parts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    part_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    aliases: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    unit_price: Mapped[float] = mapped_column(Float, nullable=False)
    stock_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reorder_level: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    covered_under_warranty: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    component_type: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)  # compressor|pcb|general


class Job(Base, TimestampMixin):
    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_engineer_started", "engineer_id", "started_at"),
        Index("ix_jobs_asset_started", "asset_id", "started_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_number: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    engineer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), nullable=False, index=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(32), default="draft", nullable=False, index=True
    )  # draft|proposed|confirmed|closed|closed_pending_approval|cancelled
    issue_description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    resolution: Mapped[str] = mapped_column(Text, default="", nullable=False)
    warranty_decision: Mapped[Optional[str]] = mapped_column(
        String(32), nullable=True
    )  # in_warranty|out_of_warranty|goodwill|amc
    billing_type: Mapped[Optional[str]] = mapped_column(
        String(32), nullable=True
    )  # warranty_claim|paid|amc
    labour_charge: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    parts_total: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    discount_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    language_used: Mapped[str] = mapped_column(String(32), default="Hinglish", nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    claim_ready: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    errors_caught_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    voice_session_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    is_seeded: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    engineer: Mapped["User"] = relationship("User")
    customer: Mapped["Customer"] = relationship("Customer")
    asset: Mapped["Asset"] = relationship("Asset")
    parts: Mapped[list["JobPart"]] = relationship("JobPart", back_populates="job", cascade="all, delete-orphan")
    documents: Mapped[list["JobDocument"]] = relationship(
        "JobDocument", back_populates="job", cascade="all, delete-orphan"
    )
    approvals: Mapped[list["Approval"]] = relationship(
        "Approval", back_populates="job", cascade="all, delete-orphan"
    )


class JobPart(Base, TimestampMixin):
    __tablename__ = "job_parts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), nullable=False, index=True)
    part_id: Mapped[int] = mapped_column(ForeignKey("parts.id"), nullable=False)
    qty: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    unit_price: Mapped[float] = mapped_column(Float, nullable=False)
    serial_number_of_old_part: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    serial_number_of_new_part: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    job: Mapped["Job"] = relationship("Job", back_populates="parts")
    part: Mapped["Part"] = relationship("Part")


class JobDocument(Base, TimestampMixin):
    __tablename__ = "job_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), nullable=False, index=True)
    doc_type: Mapped[str] = mapped_column(String(40), nullable=False)
    file_path: Mapped[str] = mapped_column(String(300), nullable=False)
    extracted_data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    job: Mapped["Job"] = relationship("Job", back_populates="documents")


class DocumentRequirement(Base, TimestampMixin):
    __tablename__ = "document_requirements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_type_key: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    required_doc_types: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    required_fields: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    description: Mapped[str] = mapped_column(String(300), default="", nullable=False)


class Policy(Base, TimestampMixin):
    __tablename__ = "policies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    value: Mapped[Any] = mapped_column(JSON, nullable=False)
    description: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    updated_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)


class Approval(Base, TimestampMixin):
    __tablename__ = "approvals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), nullable=False, index=True)
    requested_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    approver_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    type: Mapped[str] = mapped_column(String(32), nullable=False)  # discount|goodwill|out_of_policy
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    requested_value: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False, index=True)
    decision_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    job: Mapped["Job"] = relationship("Job", back_populates="approvals")
    requester: Mapped["User"] = relationship("User", foreign_keys=[requested_by])
    approver: Mapped[Optional["User"]] = relationship("User", foreign_keys=[approver_id])


class AgentAction(Base, TimestampMixin):
    __tablename__ = "agent_actions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[Optional[int]] = mapped_column(ForeignKey("jobs.id"), nullable=True, index=True)
    session_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    actor: Mapped[str] = mapped_column(String(20), nullable=False)  # agent|engineer|manager|system
    action_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    input: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    output: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="done", nullable=False)  # running|done|error
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class VoiceSession(Base, TimestampMixin):
    __tablename__ = "voice_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    engineer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    job_id: Mapped[Optional[int]] = mapped_column(ForeignKey("jobs.id"), nullable=True, index=True)
    language_detected: Mapped[str] = mapped_column(String(32), default="Hinglish", nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    turns: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    interruptions_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    corrections_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    avg_response_latency_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    p95_latency_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    estimated_cost_inr: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    engineer: Mapped["User"] = relationship("User")
    transcripts: Mapped[list["Transcript"]] = relationship(
        "Transcript", back_populates="session", cascade="all, delete-orphan"
    )


class Transcript(Base, TimestampMixin):
    __tablename__ = "transcripts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("voice_sessions.id"), nullable=False, index=True)
    speaker: Mapped[str] = mapped_column(String(20), nullable=False)  # engineer|agent
    text: Mapped[str] = mapped_column(Text, nullable=False)

    session: Mapped["VoiceSession"] = relationship("VoiceSession", back_populates="transcripts")


class KnowledgeDocument(Base, TimestampMixin):
    __tablename__ = "knowledge_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)
    file_path: Mapped[str] = mapped_column(String(300), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="indexed", nullable=False)
    uploaded_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)

    chunks: Mapped[list["KnowledgeChunk"]] = relationship(
        "KnowledgeChunk", back_populates="document", cascade="all, delete-orphan"
    )


class KnowledgeChunk(Base, TimestampMixin):
    __tablename__ = "knowledge_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("knowledge_documents.id"), nullable=False, index=True)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(JSON, default=list, nullable=False)
    meta: Mapped[dict[str, Any]] = mapped_column("metadata", JSON, default=dict, nullable=False)

    document: Mapped["KnowledgeDocument"] = relationship("KnowledgeDocument", back_populates="chunks")


class AgentConfig(Base, TimestampMixin):
    __tablename__ = "agent_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    persona_name: Mapped[str] = mapped_column(String(80), default="Gayatri", nullable=False)
    voice_name: Mapped[str] = mapped_column(String(40), default="Kore", nullable=False)
    languages_enabled: Mapped[list[str]] = mapped_column(
        JSON, default=lambda: ["Hinglish", "Hindi", "English", "Marathi", "Tamil"], nullable=False
    )
    system_prompt_extra: Mapped[str] = mapped_column(Text, default="", nullable=False)
    confidence_threshold: Mapped[float] = mapped_column(Float, default=0.75, nullable=False)
    always_require_readback: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    enabled_tools: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    greeting_style: Mapped[str] = mapped_column(String(40), default="warm_hinglish", nullable=False)
    updated_by: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class DailySummary(Base, TimestampMixin):
    __tablename__ = "daily_summaries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    scope: Mapped[str] = mapped_column(String(20), default="team", nullable=False)  # engineer|team
    engineer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class WorkflowCheckpoint(Base, TimestampMixin):
    __tablename__ = "workflow_checkpoints"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    thread_id: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id"), nullable=False, index=True)
    state_name: Mapped[str] = mapped_column(String(40), nullable=False)
    state_data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)


class SystemSettings(Base, TimestampMixin):
    __tablename__ = "system_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    company_name: Mapped[str] = mapped_column(String(160), default="CoolBreeze Appliances", nullable=False)
    cost_per_job_baseline_inr: Mapped[float] = mapped_column(Float, default=3.0, nullable=False)
    manual_baseline_seconds: Mapped[int] = mapped_column(Integer, default=420, nullable=False)
    voice_baseline_seconds: Mapped[int] = mapped_column(Integer, default=65, nullable=False)
    claim_rejection_baseline_pct: Mapped[float] = mapped_column(Float, default=8.0, nullable=False)
    demo_mode: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

