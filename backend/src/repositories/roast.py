"""
src/repositories/roast.py — Data-access layer for Roast records.

All database operations on the ``roasts`` table go through this class.
Callers (routes, background tasks) never write raw SQLAlchemy outside here.

"""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from src.models.roast import Roast
from src.schemas.scraper import RoastStatus


class RoastRepository:
    """Repository for all CRUD and query operations on :class:`Roast` records."""

    def __init__(self, session: Session) -> None:
        self.session = session

    # ── Create ────────────────────────────────────────────────────────────

    def create(
        self,
        *,
        url: str,
        domain: str,
        title: str = "",
        status: RoastStatus = RoastStatus.pending,
    ) -> Roast:
        """
        Insert a new Roast row and return the persisted instance.

        Call this as soon as a URL is submitted so it gets an ``id`` and a
        ``pending`` status before the scrape + LLM steps run.

        Parameters
        ----------
        url:
            The raw URL submitted by the user.
        domain:
            The hostname extracted from the URL.
        title:
            Page title — populated after scraping; defaults to empty string.
        status:
            Initial lifecycle status (defaults to ``pending``).
        """
        roast = Roast(url=url, domain=domain, title=title, status=status.value)
        self.session.add(roast)
        self.session.commit()
        self.session.refresh(roast)
        return roast

    # ── Read ──────────────────────────────────────────────────────────────

    def get_by_id(self, roast_id: int) -> Optional[Roast]:
        """Return the Roast with the given primary key, or ``None``."""
        stmt = select(Roast).where(Roast.id == roast_id)
        return self.session.scalar(stmt)

    def get_by_url(self, url: str) -> Optional[Roast]:
        """
        Return the most recent Roast for an exact URL match, or ``None``.

        Useful for de-duplicating repeat submissions of the same link.
        """
        stmt = (
            select(Roast)
            .where(Roast.url == url)
            .order_by(Roast.created_at.desc())
            .limit(1)
        )
        return self.session.scalar(stmt)

    def get_all(
        self,
        limit: int = 20,
        offset: int = 0,
    ) -> Tuple[List[Roast], int]:
        """
        Return a paginated list of all roasts (newest first) plus total count.

        Parameters
        ----------
        limit:
            Maximum number of rows to return (1–100).
        offset:
            Number of rows to skip for pagination.

        Returns
        -------
        (roasts, total)
            A list of ``Roast`` ORM instances and the total row count.
        """
        base_stmt = select(Roast)
        total = (
            self.session.scalar(select(func.count()).select_from(base_stmt.subquery()))
            or 0
        )

        stmt = base_stmt.order_by(Roast.created_at.desc()).limit(limit).offset(offset)
        return list(self.session.scalars(stmt)), total

    def get_by_domain(
        self,
        domain: str,
        limit: int = 20,
        offset: int = 0,
    ) -> Tuple[List[Roast], int]:
        """
        Return all roasts for a given domain, newest first, with pagination.

        Parameters
        ----------
        domain:
            Exact hostname to filter on (e.g. ``"example.com"``).
        limit:
            Page size (1–100).
        offset:
            Rows to skip.

        Returns
        -------
        (roasts, total)
        """
        base_stmt = select(Roast).where(Roast.domain == domain)
        total = (
            self.session.scalar(select(func.count()).select_from(base_stmt.subquery()))
            or 0
        )

        stmt = base_stmt.order_by(Roast.created_at.desc()).limit(limit).offset(offset)
        return list(self.session.scalars(stmt)), total

    def get_by_status(
        self,
        status: RoastStatus,
        limit: int = 20,
        offset: int = 0,
    ) -> List[Roast]:
        """
        Return roasts filtered by lifecycle status, newest first.

        Parameters
        ----------
        status:
            One of ``RoastStatus.pending``, ``RoastStatus.done``,
            or ``RoastStatus.failed``.
        """
        stmt = (
            select(Roast)
            .where(Roast.status == status.value)
            .order_by(Roast.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(self.session.scalars(stmt))

    def get_count(self) -> int:
        """Return the total number of roast records in the database."""
        stmt = select(func.count(Roast.id))
        return self.session.scalar(stmt) or 0

    # ── Update ────────────────────────────────────────────────────────────

    def mark_done(
        self,
        roast: Roast,
        *,
        title: str,
        summary: str,
        roast_text: str,
        verdict: str,
    ) -> Roast:
        """
        Populate the LLM outputs and flip status to ``done``.

        Parameters
        ----------
        roast:
            The ``Roast`` instance returned by :meth:`create`.
        title:
            Page title from the scraper.
        summary:
            LLM-generated neutral summary.
        roast_text:
            LLM-generated roast observations.
        verdict:
            LLM-generated one-liner verdict.
        """
        roast.title = title
        roast.summary = summary
        roast.roast = roast_text
        roast.verdict = verdict
        roast.status = RoastStatus.done.value
        roast.error_detail = None
        self.session.add(roast)
        self.session.commit()
        self.session.refresh(roast)
        return roast

    def mark_failed(self, roast: Roast, *, error_detail: str) -> Roast:
        """
        Flip status to ``failed`` and record the error message.

        Parameters
        ----------
        roast:
            The ``Roast`` instance to mark as failed.
        error_detail:
            Human-readable description of what went wrong (scraper or LLM error).
        """
        roast.status = RoastStatus.failed.value
        roast.error_detail = error_detail
        self.session.add(roast)
        self.session.commit()
        self.session.refresh(roast)
        return roast

    def update(self, roast: Roast) -> Roast:
        """
        Persist any in-place mutations made to a ``Roast`` instance.

        Prefer the typed helpers (:meth:`mark_done`, :meth:`mark_failed`)
        where possible; use this for ad-hoc attribute changes.
        """
        self.session.add(roast)
        self.session.commit()
        self.session.refresh(roast)
        return roast

    # ── Delete ────────────────────────────────────────────────────────────

    def delete(self, roast: Roast) -> None:
        """Hard-delete a roast record from the database."""
        self.session.delete(roast)
        self.session.commit()
