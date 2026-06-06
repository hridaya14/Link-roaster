"""
src/routers/roasts.py — HTTP endpoints for Link Roaster's core roast workflow.

Endpoints
---------
POST /roasts          – Submit a URL → scrape → LLM → persist → return result
GET  /roasts          – Paginated history of all past roasts
GET  /roasts/{id}     – Fetch one roast by its primary key
"""

from __future__ import annotations

import logging
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Path, Query, status

from src.dependencies import LLMServiceDep, ScraperServiceDep, SessionDep
from src.repositories.roast import RoastRepository
from src.schemas.scraper import (
    ErrorResponse,
    RoastListResponse,
    RoastRecord,
    RoastRequest,
    RoastStatus,
)
from src.services.llm.client import LLMError
from src.services.scraper.client import ScraperError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/roasts", tags=["roasts"])


# ─────────────────────────────────────────────────────────────────────────────
# POST /roasts — create a new roast
# ─────────────────────────────────────────────────────────────────────────────


@router.post(
    "/",
    response_model=RoastRecord,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a URL for roasting",
    description=(
        "Scrapes the given URL, feeds the content to the LLM, and persists the "
        "generated summary, roast, and verdict. "
        "If the page cannot be fetched (paywall, timeout, HTTP error, etc.) the "
        "LLM is still invoked and produces a roast of the failure itself. "
        "Returns the full roast record on success."
    ),
    responses={
        422: {"model": ErrorResponse, "description": "Invalid or private URL"},
        502: {"model": ErrorResponse, "description": "LLM service failure"},
    },
)
async def create_roast(
    body: RoastRequest,
    db: SessionDep,
    scraper: ScraperServiceDep,
    llm: LLMServiceDep,
) -> RoastRecord:
    """
    Full roast pipeline:

    1. Validate the URL (handled by ``RoastRequest``).
    2. Insert a ``pending`` Roast row immediately so the record has an ID.
    3. Attempt to scrape the URL.
       - On success → call ``llm.roast_page(page)``.
       - On ``ScraperError`` → call ``llm.roast_error(url, exc)`` so the LLM
         still produces output about the failure.
    4. Persist the LLM result and flip status to ``done``.
    5. If the LLM itself fails → flip status to ``failed`` and raise HTTP 502.
    """
    url = body.url_str
    domain = urlparse(url).hostname or url

    repo = RoastRepository(db)

    # Step 1 — create a pending row immediately
    roast_row = repo.create(url=url, domain=domain)
    logger.info("Created pending roast id=%d for %s", roast_row.id, url)

    # Step 2 — scrape (best-effort; errors are roasted rather than raised)
    scraper_exc: ScraperError | None = None
    page = None

    try:
        page = await scraper.scrape(url)
        logger.info("Scrape succeeded for %s — %d words", url, page.word_count)
    except ScraperError as exc:
        scraper_exc = exc
        logger.warning("Scrape failed for %s: %s", url, exc)

    # Step 3 — LLM (always called, even when scraping failed)
    try:
        if page is not None:
            llm_result = await llm.roast_page(page)
        else:
            llm_result = await llm.roast_error(url, scraper_exc)  # type: ignore[arg-type]
    except LLMError as exc:
        # LLM itself failed — mark the record and surface a 502
        error_msg = str(exc)
        repo.mark_failed(roast_row, error_detail=error_msg)
        logger.error("LLM failed for %s: %s", url, error_msg)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"LLM service error: {error_msg}",
        )

    # Step 4 — persist LLM outputs
    title = page.title if page else ""
    roast_row = repo.mark_done(
        roast_row,
        title=title,
        summary=llm_result.summary,
        roast_text=llm_result.roast,
        verdict=llm_result.verdict,
    )
    logger.info("Roast id=%d complete — verdict: %.80s", roast_row.id, llm_result.verdict)

    return RoastRecord.model_validate(roast_row)


# ─────────────────────────────────────────────────────────────────────────────
# GET /roasts — paginated history
# ─────────────────────────────────────────────────────────────────────────────


@router.get(
    "/",
    response_model=RoastListResponse,
    summary="Fetch roast history",
    description=(
        "Returns a paginated list of all roasts ordered by creation time "
        "(newest first). Optionally filter by domain or status."
    ),
)
def list_roasts(
    db: SessionDep,
    page: int = Query(default=1, ge=1, description="Page number (1-indexed)"),
    page_size: int = Query(default=20, ge=1, le=100, description="Results per page"),
    domain: str | None = Query(default=None, description="Filter by exact domain (e.g. example.com)"),
    roast_status: RoastStatus | None = Query(default=None, alias="status", description="Filter by status"),
) -> RoastListResponse:
    """
    Return a paginated list of roast records.

    Supports optional filtering by ``domain`` and ``status`` query params.
    Results are always ordered newest-first.
    """
    repo = RoastRepository(db)
    offset = (page - 1) * page_size

    if domain:
        roasts, total = repo.get_by_domain(domain, limit=page_size, offset=offset)
    elif roast_status:
        roasts = repo.get_by_status(roast_status, limit=page_size, offset=offset)
        total = repo.get_count()
    else:
        roasts, total = repo.get_all(limit=page_size, offset=offset)

    return RoastListResponse(
        items=[RoastRecord.model_validate(r) for r in roasts],
        total=total,
        page=page,
        page_size=page_size,
    )


# ─────────────────────────────────────────────────────────────────────────────
# GET /roasts/{roast_id} — single roast lookup
# ─────────────────────────────────────────────────────────────────────────────


@router.get(
    "/{roast_id}",
    response_model=RoastRecord,
    summary="Fetch a specific roast",
    description="Return the full roast record for the given ID.",
    responses={
        404: {"model": ErrorResponse, "description": "Roast not found"},
    },
)
def get_roast(
    db: SessionDep,
    roast_id: int = Path(..., ge=1, description="Primary key of the roast record"),
) -> RoastRecord:
    """Return a single roast by its primary-key ID."""
    repo = RoastRepository(db)
    roast = repo.get_by_id(roast_id)

    if roast is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Roast with id={roast_id} not found.",
        )

    return RoastRecord.model_validate(roast)
