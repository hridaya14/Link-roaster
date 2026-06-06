"""
LLM service client for the Link Roaster backend.
"""

from __future__ import annotations

import json
import logging
from typing import Optional

import openai
from pydantic import ValidationError
from src.config import Settings, get_settings
from src.schemas.scraper import LLMRoastResult, ScrapedPage
from src.services.llm.prompts import (
    build_error_prompt,
    build_system_prompt,
    build_user_prompt,
)
from src.services.scraper.client import ScraperError

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# Exceptions
# ─────────────────────────────────────────────────────────────────────────────


class LLMError(Exception):
    """Base class for all LLM service errors."""


class LLMAPIError(LLMError):
    """
    Raised when the NIM API returns an HTTP-level error (auth failure,
    rate limit, server error, etc.).
    """

    def __init__(self, message: str, status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class LLMParseError(LLMError):
    """
    Raised when the model's response cannot be parsed as valid JSON or does
    not conform to the ``LLMRoastResult`` schema.
    """


class LLMTimeoutError(LLMError):
    """Raised when the NIM API call exceeds the configured timeout."""


# ─────────────────────────────────────────────────────────────────────────────
# Service
# ─────────────────────────────────────────────────────────────────────────────


class LLMService:
    """
    Async LLM service that generates a roast + summary for a scraped page,
    backed by NVIDIA NIM via the OpenAI-compatible API.

    Typical usage
    -------------
    ::

        settings = get_settings()
        service = LLMService(settings)

        # Happy path — pass the ScrapedPage from ScraperService
        result: LLMRoastResult = await service.roast_page(scraped_page)

        # Scraper failed — pass the URL and the exception
        result: LLMRoastResult = await service.roast_error(url, scraper_exc)

    All failures raise an ``LLMError`` subclass.
    """

    def __init__(self, settings: Optional[Settings] = None) -> None:
        self.settings = settings or get_settings()
        # AsyncOpenAI pointed at the NIM base URL — works for both the cloud
        # catalog (https://integrate.api.nvidia.com/v1) and self-hosted NIMs.
        self._client = openai.AsyncOpenAI(
            api_key=self.settings.nvidia_api_key_str,
            base_url=self.settings.llm_base_url,
        )

    # ── Public API ────────────────────────────────────────────────────────

    async def roast_page(self, page: ScrapedPage) -> LLMRoastResult:
        """
        Generate a roast + summary for a successfully scraped page.

        Parameters
        ----------
        page:
            A ``ScrapedPage`` produced by ``ScraperService.scrape()``.

        Returns
        -------
        LLMRoastResult
            Validated summary, roast, and verdict.

        Raises
        ------
        LLMAPIError     – NIM API failure
        LLMParseError   – model output is invalid JSON / schema mismatch
        LLMTimeoutError – API call timed out
        """
        user_prompt = build_user_prompt(page)
        logger.info(
            "Roasting page — url=%s words=%d thin=%s",
            page.url,
            page.word_count,
            page.is_thin_content,
        )
        return await self._call_llm(user_prompt, context_label=page.url)

    async def roast_error(self, url: str, exc: ScraperError) -> LLMRoastResult:
        """
        Generate a roast acknowledging a scraper failure (paywall, timeout,
        HTTP error, unsupported content type, etc.).

        The LLM is still asked to return all three fields; it roasts the
        failure situation rather than the page content.

        Parameters
        ----------
        url:
            The URL that the scraper attempted to fetch.
        exc:
            The ``ScraperError`` subclass instance raised by the scraper.

        Returns
        -------
        LLMRoastResult
            Validated summary, roast, and verdict (about the failure).

        Raises
        ------
        LLMAPIError     – NIM API failure
        LLMParseError   – model output is invalid JSON / schema mismatch
        LLMTimeoutError – API call timed out
        """
        error_type = type(exc).__name__
        error_detail = str(exc)

        logger.info(
            "Roasting scraper error — url=%s error_type=%s",
            url,
            error_type,
        )

        user_prompt = build_error_prompt(
            url=url,
            error_type=error_type,
            error_detail=error_detail,
        )
        return await self._call_llm(user_prompt, context_label=url)

    # ── Convenience dispatcher ────────────────────────────────────────────

    async def roast(
        self,
        url: str,
        page: Optional[ScrapedPage] = None,
        exc: Optional[ScraperError] = None,
    ) -> LLMRoastResult:
        """
        Unified dispatcher: call ``roast_page`` if a page is provided,
        otherwise call ``roast_error``.

        Exactly one of *page* or *exc* must be supplied.

        Parameters
        ----------
        url:
            The original URL (used for logging and error prompts).
        page:
            A successfully scraped page; mutually exclusive with *exc*.
        exc:
            A scraper exception; mutually exclusive with *page*.

        Raises
        ------
        ValueError  – if neither or both of page/exc are supplied
        LLMError    – any LLM-layer failure
        """
        if page is not None and exc is not None:
            raise ValueError("Supply either 'page' or 'exc', not both.")
        if page is None and exc is None:
            raise ValueError("Supply one of 'page' or 'exc'.")

        if page is not None:
            return await self.roast_page(page)
        return await self.roast_error(url, exc)  # type: ignore[arg-type]

    # ── LLM call ─────────────────────────────────────────────────────────

    async def _call_llm(self, user_prompt: str, context_label: str) -> LLMRoastResult:
        """
        Send a chat-completion request to the NIM endpoint and parse the
        response into a validated ``LLMRoastResult``.

        JSON mode
        ---------
        When ``config.json_mode`` is ``True``, the request includes
        ``response_format={"type": "json_object"}`` which instructs
        compatible models to guarantee well-formed JSON output.  Set
        ``LLM__JSON_MODE=false`` in .env for models that do not support
        this feature — the JSON-extraction fallback in ``_parse_response``
        will handle the raw text.

        Parameters
        ----------
        user_prompt:
            The fully constructed user-turn message.
        context_label:
            A short label (usually the URL) used in log messages.

        Returns
        -------
        LLMRoastResult

        Raises
        ------
        LLMAPIError
        LLMParseError
        LLMTimeoutError
        """
        system_prompt = build_system_prompt()

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        kwargs: dict = dict(
            model=self.settings.llm_model,
            messages=messages,
            max_tokens=self.settings.llm_max_tokens,
            temperature=self.settings.llm_temperature,
        )
        if self.settings.llm_json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        try:
            response = await self._client.chat.completions.create(**kwargs)

        except openai.APITimeoutError as exc:
            raise LLMTimeoutError(f"NIM API timed out for {context_label!r}.") from exc

        except openai.AuthenticationError as exc:
            raise LLMAPIError(
                "NVIDIA API key is invalid or missing.",
                status_code=401,
            ) from exc

        except openai.RateLimitError as exc:
            raise LLMAPIError(
                "NIM API rate limit exceeded. Retry after a short delay.",
                status_code=429,
            ) from exc

        except openai.APIStatusError as exc:
            raise LLMAPIError(
                f"NIM API error {exc.status_code}: {exc.message}",
                status_code=exc.status_code,
            ) from exc

        except openai.APIConnectionError as exc:
            raise LLMAPIError(
                f"Could not connect to the NIM endpoint "
                f"({self.settings.llm_base_url}): {exc}"
            ) from exc

        raw_text = self._extract_text(response)
        logger.debug(
            "LLM raw response for %r: %.200s",
            context_label,
            raw_text,
        )

        return self._parse_response(raw_text, context_label)

    # ── Response extraction ───────────────────────────────────────────────

    @staticmethod
    def _extract_text(response: openai.types.chat.ChatCompletion) -> str:
        """
        Pull the assistant message content from an OpenAI-compat
        ``ChatCompletion`` object.

        NIM follows the OpenAI spec: the content is at
        ``response.choices[0].message.content``.
        """
        if not response.choices:
            return ""
        content = response.choices[0].message.content
        return (content or "").strip()

    # ── Response parsing ──────────────────────────────────────────────────

    @staticmethod
    def _parse_response(raw_text: str, context_label: str) -> LLMRoastResult:
        """
        Parse the raw LLM text into a validated ``LLMRoastResult``.

        Strategy
        --------
        1. Try ``json.loads`` on the full response text.
           (When ``json_mode=True`` the model returns clean JSON.)
        2. If that fails, attempt to extract a JSON object substring — a
           best-effort recovery when the model emits a prose preamble.
        3. Validate the parsed dict with ``LLMRoastResult.model_validate``.

        Raises
        ------
        LLMParseError
            If neither strategy succeeds or the object is schema-invalid.
        """
        # Strategy 1 — direct parse
        data = _try_json_loads(raw_text)

        # Strategy 2 — extract first JSON object from surrounding text
        if data is None:
            data = _extract_json_object(raw_text)

        if data is None:
            logger.error(
                "LLM returned non-JSON response for %r: %.400s",
                context_label,
                raw_text,
            )
            raise LLMParseError(
                f"Model response is not valid JSON for {context_label!r}. "
                f"Raw snippet: {raw_text[:200]!r}"
            )

        try:
            result = LLMRoastResult.model_validate(data)
        except ValidationError as exc:
            logger.error(
                "LLM response failed schema validation for %r: %s",
                context_label,
                exc,
            )
            raise LLMParseError(
                f"Model JSON does not match the expected schema for "
                f"{context_label!r}: {exc}"
            ) from exc

        logger.info(
            "LLM roast complete for %r — verdict: %.80s",
            context_label,
            result.verdict,
        )
        return result


# ─────────────────────────────────────────────────────────────────────────────
# Module-level JSON helpers
# ─────────────────────────────────────────────────────────────────────────────


def _try_json_loads(text: str) -> Optional[dict]:
    """Return ``json.loads(text)`` or ``None`` on failure."""
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except (json.JSONDecodeError, ValueError):
        pass
    return None


def _extract_json_object(text: str) -> Optional[dict]:
    """
    Find the first ``{...}`` substring in *text* and try to parse it.

    Best-effort recovery for models that emit a short preamble before
    their JSON (e.g. "Here is the result:\n{…}").
    """
    start = text.find("{")
    if start == -1:
        return None

    depth = 0
    for i, ch in enumerate(text[start:], start=start):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                candidate = text[start : i + 1]
                return _try_json_loads(candidate)

    return None
