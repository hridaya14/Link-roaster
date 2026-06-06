from functools import lru_cache
from typing import Annotated, Generator

from fastapi import Depends, Request
from sqlalchemy.orm import Session
from src.config import Settings
from src.db.interfaces.base import BaseDatabase
from src.services.llm.client import LLMService
from src.services.scraper.client import ScraperService


@lru_cache
def get_settings() -> Settings:
    """Get application settings."""
    return Settings()


def get_request_settings(request: Request) -> Settings:
    """Get settings from the request state."""
    return request.app.state.settings


def get_database(request: Request) -> BaseDatabase:
    """Get database from the request state."""
    return request.app.state.database


def get_db_session(
    database: Annotated[BaseDatabase, Depends(get_database)],
) -> Generator[Session, None, None]:
    """Get database session dependency."""
    with database.get_session() as session:
        yield session


def get_scraper_service() -> ScraperService:
    """
    Provide a ScraperService instance.

    ScraperService is stateless and cheap to construct; a new instance is
    created per request so config changes (e.g. in tests) are picked up
    immediately without clearing the lru_cache.
    """
    return ScraperService()


def get_llm_service(
    settings: Annotated[Settings, Depends(get_settings)],
) -> LLMService:
    """
    Provide an LLMService instance wired to the current Settings.

    The underlying OpenAI-compat client is lightweight; a new LLMService is
    constructed per request to stay in sync with any settings overrides.
    """
    return LLMService(settings=settings)


# ── Typed dependency aliases ──────────────────────────────────────────────────

SettingsDep = Annotated[Settings, Depends(get_settings)]
DatabaseDep = Annotated[BaseDatabase, Depends(get_database)]
SessionDep = Annotated[Session, Depends(get_db_session)]
ScraperServiceDep = Annotated[ScraperService, Depends(get_scraper_service)]
LLMServiceDep = Annotated[LLMService, Depends(get_llm_service)]
