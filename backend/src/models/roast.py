"""
src/models/roast.py — SQLAlchemy ORM model for a generated roast record.

Each row represents one URL that was submitted to Link Roaster, along with
the scraped metadata and the LLM-generated summary, roast, and verdict.
Rows are written once and never mutated (status tracks async lifecycle).
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Index, Integer, String, Text, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from src.db.interfaces.postgresql import Base


class Roast(Base):
    """
    Persisted record of a single Link Roaster analysis.

    Columns
    -------
    id              – auto-incrementing primary key
    url             – the original URL submitted by the user
    domain          – hostname extracted from the URL (for filtering/display)
    title           – page title scraped from the HTML
    summary         – 2-3 sentence neutral summary produced by the LLM
    roast           – sharp observations produced by the LLM
    verdict         – single punchy one-liner produced by the LLM
    status          – lifecycle state: "pending" | "done" | "failed"
    error_detail    – populated when status = "failed"; holds the error message
    created_at      – UTC timestamp set on INSERT, never updated
    """

    __tablename__ = "roasts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    url: Mapped[str] = mapped_column(String(2048), nullable=False, index=True)
    domain: Mapped[str] = mapped_column(String(253), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False, default="")

    # LLM outputs — nullable until status transitions to "done"
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    roast: Mapped[str | None] = mapped_column(Text, nullable=True)
    verdict: Mapped[str | None] = mapped_column(String(280), nullable=True)

    # Lifecycle
    status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="pending",
        index=True,
    )
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # ── Composite indexes ──────────────────────────────────────────────────
    __table_args__ = (
        # Fast lookup of all roasts for a domain, newest first
        Index("ix_roasts_domain_created", "domain", "created_at"),
    )

    def __repr__(self) -> str:
        return (
            f"<Roast id={self.id} status={self.status!r} "
            f"domain={self.domain!r} url={self.url[:60]!r}>"
        )
