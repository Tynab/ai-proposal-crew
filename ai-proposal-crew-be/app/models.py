from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(160))
    password_hash: Mapped[str] = mapped_column(String(255))
    # Bumped on logout so every token issued before it stops working.
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Proposal(Base):
    __tablename__ = "proposals"
    __table_args__ = (Index("ix_proposals_user_created", "user_id", "created_at"),)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    # Nullable only for rows created before accounts existed; new rows always set it.
    user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE", name="fk_proposals_user_id_users"),
        nullable=True,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(180))
    client_name: Mapped[str] = mapped_column(String(160))
    company_name: Mapped[str] = mapped_column(String(160))
    language: Mapped[str] = mapped_column(String(30), default="Tiếng Việt")
    client_brief: Mapped[str] = mapped_column(Text)
    service_description: Mapped[str] = mapped_column(Text)
    budget: Mapped[str] = mapped_column(String(120), default="")
    timeline: Mapped[str] = mapped_column(String(120), default="")
    constraints: Mapped[str] = mapped_column(Text, default="")

    status: Mapped[str] = mapped_column(String(30), default="queued", index=True)
    current_stage: Mapped[str] = mapped_column(String(120), default="Đang chờ xử lý")
    # How many of the four agents have finished in the current run (0-4).
    current_step: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    requirements_analysis: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    solution_plan: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    risk_review: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    final_markdown: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class ProposalRun(Base):
    """One row per Crew run that was queued; counts runs for the daily limit."""

    __tablename__ = "proposal_runs"
    __table_args__ = (Index("ix_proposal_runs_user_created", "user_id", "created_at"),)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"))
    proposal_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("proposals.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
