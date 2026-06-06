from __future__ import annotations

import re
from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import (
    AnyHttpUrl,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

# ─────────────────────────────────────────────────────────────────────────────
# Shared helpers
# ─────────────────────────────────────────────────────────────────────────────

_PRIVATE_HOST_RE = re.compile(
    r"^("
    r"localhost"
    r"|127\."
    r"|0\.0\.0\.0"
    r"|10\."
    r"|172\.(1[6-9]|2\d|3[01])\."
    r"|192\.168\."
    r"|169\.254\."  # link-local
    r"|::1"  # IPv6 loopback
    r"|fc[0-9a-f]{2}:"  # IPv6 ULA
    r"|fd[0-9a-f]{2}:"  # IPv6 ULA
    r")",
    re.IGNORECASE,
)


def _assert_public_host(host: str) -> None:
    """Raise ValueError if *host* is private, loopback, or link-local."""
    if not host or "." not in host:
        raise ValueError(f"'{host}' is not a valid public hostname.")
    if _PRIVATE_HOST_RE.match(host):
        raise ValueError(
            f"Requests to private or internal addresses are not permitted "
            f"(blocked host: {host!r})."
        )


# ─────────────────────────────────────────────────────────────────────────────
# Enums
# ─────────────────────────────────────────────────────────────────────────────


class RoastStatus(str, Enum):
    pending = "pending"
    done = "done"
    failed = "failed"


# ─────────────────────────────────────────────────────────────────────────────
# Scraper layer
# ─────────────────────────────────────────────────────────────────────────────


class URLInput(BaseModel):
    """
    Validates and normalises a raw URL string before any network I/O.
    """

    url: AnyHttpUrl

    @field_validator("url", mode="after")
    @classmethod
    def block_private_hosts(cls, v: AnyHttpUrl) -> AnyHttpUrl:
        _assert_public_host(v.host or "")
        return v

    @property
    def url_str(self) -> str:
        """Plain string form — strips the Pydantic Url wrapper."""
        return str(self.url)


class ScraperConfig(BaseModel):
    """
    All tuneable knobs for ScraperService, with field-level constraints.
    """

    model_config = ConfigDict(frozen=True)

    # Timeouts
    connect_timeout: float = Field(
        default=5.0,
        gt=0,
        le=30,
        description="Seconds to wait for a TCP connection.",
    )
    read_timeout: float = Field(
        default=10.0,
        gt=0,
        le=60,
        description="Seconds to wait for the full response body.",
    )

    # Redirect behaviour
    follow_redirects: bool = True
    max_redirects: int = Field(default=5, ge=0, le=10)

    # Size guards
    max_content_bytes: int = Field(
        default=5 * 1024 * 1024,
        gt=0,
        le=50 * 1024 * 1024,
        description="Streaming response is aborted above this byte count (default 5 MB).",
    )
    max_llm_chars: int = Field(
        default=12_000,
        gt=0,
        le=100_000,
        description="Content is hard-truncated to this many chars before LLM injection (≈ 3 000 tokens).",
    )

    # Content quality
    thin_content_threshold: int = Field(
        default=50,
        ge=0,
        description="Pages with fewer words than this are flagged as thin content.",
    )

    # Identity
    user_agent: str = Field(
        default="LinkRoaster/1.0 (+https://linkroaster.app)",
        min_length=1,
    )

    @model_validator(mode="after")
    def connect_must_not_exceed_read(self) -> "ScraperConfig":
        if self.connect_timeout > self.read_timeout:
            raise ValueError(
                f"connect_timeout ({self.connect_timeout}s) must not exceed "
                f"read_timeout ({self.read_timeout}s)."
            )
        return self


class ScrapedPage(BaseModel):
    """
    Structured result returned by ScraperService.scrape().

    Replaces the ScrapedContent dataclass.  Being a Pydantic model means:
      - .model_dump()       → dict ready for JSON storage
      - .model_dump_json()  → serialised string, no extra steps
      - field validation catches bad word_count / empty required strings
        at construction time instead of silently storing garbage

    The to_llm_context() method is preserved from the dataclass.
    """

    url: str = Field(min_length=1)
    domain: str = Field(min_length=1)
    title: str
    description: str
    keywords: list[str] = Field(default_factory=list)
    main_content: str
    word_count: int = Field(ge=0)
    is_thin_content: bool
    og_data: dict[str, str] = Field(default_factory=dict)

    def to_llm_context(self) -> str:
        """
        Render a labelled plain-text block suitable for injecting directly
        into a Claude prompt.

        Layout
        ------
        URL / Domain / Title / Description
        Open Graph metadata  (if present)
        Keywords             (if present)
        [thin-content warning — if flagged]
        --- Page content (N words) ---
        <body text>
        """
        lines: list[str] = [
            f"URL: {self.url}",
            f"Domain: {self.domain}",
            f"Title: {self.title or '(no title found)'}",
        ]

        if self.description:
            lines.append(f"Description: {self.description}")

        if self.og_data:
            og_block = "\n".join(f"  {k}: {v}" for k, v in self.og_data.items())
            lines.append(f"Open Graph metadata:\n{og_block}")

        if self.keywords:
            lines.append(f"Keywords: {', '.join(self.keywords[:10])}")

        if self.is_thin_content:
            lines.append(
                "\n[WARNING] Thin content: this page has very little readable text. "
                "It may be paywalled, JavaScript-rendered, or a login/redirect page. "
                "Work with whatever is available and acknowledge the limitation."
            )

        lines.append(
            f"\n--- Page content ({self.word_count} words) ---\n{self.main_content}"
        )

        return "\n".join(lines)


# ─────────────────────────────────────────────────────────────────────────────
# LLM layer
# ─────────────────────────────────────────────────────────────────────────────


class LLMRoastResult(BaseModel):
    """
    The structured JSON object we ask Claude to return.

    Parse the raw LLM response directly:

        result = LLMRoastResult.model_validate_json(llm_response_text)

    Validators
    ----------
    - All three fields are stripped of leading/trailing whitespace.
    - verdict is soft-trimmed to the first sentence if the model over-generates
      (the prompt asks for one line; this is a safety net).
    - Length bounds surface prompt/model drift early rather than storing
      runaway text in the database.
    """

    summary: str = Field(
        min_length=1,
        max_length=1_000,
        description="2–3 sentence neutral summary of the page.",
    )
    roast: str = Field(
        min_length=1,
        max_length=2_000,
        description="Sharp observations about what is interesting or questionable.",
    )
    verdict: str = Field(
        min_length=1,
        max_length=280,  # tweet-length: one punchy line
        description="Single-line verdict.",
    )

    @field_validator("summary", "roast", "verdict", mode="before")
    @classmethod
    def strip_whitespace(cls, v: object) -> object:
        return v.strip() if isinstance(v, str) else v

    @field_validator("verdict", mode="after")
    @classmethod
    def trim_to_first_sentence(cls, v: str) -> str:
        """If the model returns multiple sentences, keep only the first."""
        sentences = re.split(r"(?<=[.!?])\s+", v.strip())
        return sentences[0] if sentences else v


# ─────────────────────────────────────────────────────────────────────────────
# API layer
# ─────────────────────────────────────────────────────────────────────────────


class RoastRequest(BaseModel):
    """
    Request body for POST /roast.
    """

    url: AnyHttpUrl

    @field_validator("url", mode="after")
    @classmethod
    def block_private_hosts(cls, v: AnyHttpUrl) -> AnyHttpUrl:
        _assert_public_host(v.host or "")
        return v

    @property
    def url_str(self) -> str:
        return str(self.url)


class RoastRecord(BaseModel):
    """
    Full roast record returned by GET /roasts and POST /roast.

    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    url: str
    domain: str
    title: str
    summary: Optional[str] = None
    roast: Optional[str] = None
    verdict: Optional[str] = None
    status: RoastStatus
    created_at: datetime

    @property
    def short_url(self) -> str:
        """Display-friendly URL capped at 60 characters."""
        return self.url if len(self.url) <= 60 else self.url[:57] + "..."


class RoastListResponse(BaseModel):
    """Paginated response envelope for GET /roasts."""

    items: list[RoastRecord]
    total: int = Field(ge=0, description="Total number of roasts in the database.")
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)

    @property
    def has_next(self) -> bool:
        return self.page * self.page_size < self.total

    @property
    def has_prev(self) -> bool:
        return self.page > 1

    @property
    def total_pages(self) -> int:
        if self.page_size == 0:
            return 0
        return -(-self.total // self.page_size)  # ceiling division


class ErrorResponse(BaseModel):
    """Standardised error envelope for all 4xx / 5xx responses."""

    error: str
    detail: Optional[str] = None
    status_code: int = Field(ge=100, le=599)
