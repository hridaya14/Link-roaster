"""
Async, class-based web scraper for Link Roaster.

Fetches a URL, extracts structured page content, and returns a
ScrapedContent object whose .to_llm_context() method renders a clean
text block ready to be injected into a LLM prompt.

"""

from __future__ import annotations

import logging
import re
from typing import Optional
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup
from pydantic import ValidationError
from src.schemas.scraper import ScrapedPage, ScraperConfig, URLInput

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# Exceptions
# ─────────────────────────────────────────────────────────────────────────────


class ScraperError(Exception):
    """Base class for all scraper errors. Catch this to handle any failure."""


class InvalidURLError(ScraperError):
    """Raised before any network I/O when the URL is malformed."""


class FetchError(ScraperError):
    """Raised on HTTP 4xx / 5xx responses or unrecoverable network errors."""

    def __init__(self, message: str, status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class PageTimeoutError(ScraperError):
    """Raised when the remote server exceeds the configured timeout."""


class ContentTooLargeError(ScraperError):
    """Raised when the response body would exceed the configured size cap."""


class UnsupportedContentTypeError(ScraperError):
    """Raised when the page is not HTML (e.g. a PDF or binary asset)."""


# ScraperConfig lives in schemas.py


# ScrapedContent (now ScrapedPage) lives in schemas.py


# ─────────────────────────────────────────────────────────────────────────────
# Service
# ─────────────────────────────────────────────────────────────────────────────


class ScraperService:
    """
    Async web scraper with validation, timeout, and size guards.

    The public interface is a single coroutine:

        content: ScrapedContent = await service.scrape(url)

    All failure modes raise a ScraperError subclass; callers can either
    catch the base class or handle each case specifically.
    """

    # Subtrees that add zero useful text for an LLM
    _NOISE_TAGS: tuple[str, ...] = (
        "script",
        "style",
        "noscript",
        "nav",
        "footer",
        "header",
        "aside",
        "iframe",
        "form",
        "button",
        "input",
        "select",
        "textarea",
        "svg",
        "canvas",
    )

    # Semantic containers tried in priority order; first one with ≥ 20 words wins
    _CONTENT_SELECTORS: tuple[str, ...] = (
        "article",
        'div[role="main"]',
        "main",
        '[id="content"]',
        '[id="main-content"]',
        '[class*="article-body"]',
        '[class*="post-body"]',
        '[class*="entry-content"]',
        '[class*="page-content"]',
        "body",
    )

    # Only attempt to parse these MIME types
    _ACCEPTED_CONTENT_TYPES: tuple[str, ...] = (
        "text/html",
        "application/xhtml+xml",
    )

    # OG / article meta keys we care about
    _OG_KEYS: tuple[str, ...] = (
        "og:site_name",
        "og:type",
        "og:url",
        "article:author",
        "article:published_time",
        "article:section",
    )

    def __init__(self, config: Optional[ScraperConfig] = None) -> None:
        self.config = config or ScraperConfig()

    # ── Public API ────────────────────────────────────────────────────────

    async def scrape(self, url: str) -> ScrapedPage:
        """
        Fetch *url* and return a ScrapedPage ready for an LLM prompt.

        URL validation is delegated to URLInput (schemas.py), which
        enforces http/https scheme and blocks private/internal hosts.
        All other failures raise a ScraperError subclass.

        Raises
        ------
        InvalidURLError           – bad / unsupported URL before any I/O
        PageTimeoutError          – server too slow
        FetchError                – HTTP error or network failure
        ContentTooLargeError      – response body over the size cap
        UnsupportedContentTypeError – page is not HTML
        """
        try:
            validated = URLInput(url=url)
        except ValidationError as exc:
            first = exc.errors()[0]
            raise InvalidURLError(first.get("msg", str(exc))) from exc

        html = await self._fetch(validated.url_str)
        return self._parse(validated.url_str, html)

    # ── Step 2: HTTP fetch ────────────────────────────────────────────────

    async def _fetch(self, url: str) -> str:
        """
        Stream-download the page and return its decoded HTML.

        Guards applied (in order):
          1. Connect + read timeouts via httpx.Timeout
          2. HTTP 4xx / 5xx → FetchError
          3. Non-HTML Content-Type → UnsupportedContentTypeError
          4. Content-Length header pre-check → ContentTooLargeError
          5. Streaming byte-counter cap → ContentTooLargeError
        """
        timeout = httpx.Timeout(
            connect=self.config.connect_timeout,
            read=self.config.read_timeout,
            write=5.0,
            pool=5.0,
        )
        headers = {
            "User-Agent": self.config.user_agent,
            "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            # Disable compression so we can count raw bytes accurately
            "Accept-Encoding": "identity",
        }

        try:
            async with httpx.AsyncClient(
                follow_redirects=self.config.follow_redirects,
                max_redirects=self.config.max_redirects,
                timeout=timeout,
            ) as client:
                async with client.stream("GET", url, headers=headers) as response:
                    # Guard 1 – HTTP errors
                    if response.status_code >= 400:
                        raise FetchError(
                            f"HTTP {response.status_code} from {url}",
                            status_code=response.status_code,
                        )

                    # Guard 2 – Content-Type
                    content_type = response.headers.get("content-type", "")
                    if not any(
                        ct in content_type for ct in self._ACCEPTED_CONTENT_TYPES
                    ):
                        raise UnsupportedContentTypeError(
                            f"Expected HTML but got '{content_type}' for {url}"
                        )

                    # Guard 3 – Content-Length pre-check (when header is present)
                    declared = response.headers.get("content-length")
                    if declared and int(declared) > self.config.max_content_bytes:
                        raise ContentTooLargeError(
                            f"Content-Length ({int(declared) // 1024} KB) exceeds "
                            f"the {self.config.max_content_bytes // 1024} KB limit."
                        )

                    # Guard 4 – Streaming byte cap
                    chunks: list[bytes] = []
                    total_bytes = 0
                    async for chunk in response.aiter_bytes(chunk_size=32_768):
                        total_bytes += len(chunk)
                        if total_bytes > self.config.max_content_bytes:
                            raise ContentTooLargeError(
                                f"Response body exceeded "
                                f"{self.config.max_content_bytes // 1024} KB limit."
                            )
                        chunks.append(chunk)

                    raw_bytes = b"".join(chunks)
                    encoding = response.encoding or "utf-8"
                    logger.debug(
                        "Fetched %s — %d bytes (encoding: %s)",
                        url,
                        total_bytes,
                        encoding,
                    )
                    return raw_bytes.decode(encoding, errors="replace")

        except httpx.TimeoutException as exc:
            raise PageTimeoutError(
                f"Timed out fetching {url} "
                f"(connect={self.config.connect_timeout}s, "
                f"read={self.config.read_timeout}s)."
            ) from exc

        except httpx.TooManyRedirects as exc:
            raise FetchError(
                f"Exceeded {self.config.max_redirects} redirects for {url}."
            ) from exc

        except httpx.RequestError as exc:
            # DNS failure, connection refused, SSL error, etc.
            raise FetchError(f"Network error fetching {url}: {exc}") from exc

    # ── Step 3: HTML parsing ──────────────────────────────────────────────

    def _parse(self, url: str, html: str) -> ScrapedPage:
        """Parse raw HTML into a ScrapedPage instance."""
        soup = BeautifulSoup(html, "html.parser")
        domain = urlparse(url).hostname or url

        title = self._extract_title(soup)
        description = self._extract_description(soup)
        keywords = self._extract_keywords(soup)
        og_data = self._extract_og_data(soup)
        raw_text = self._extract_main_content(soup)
        content = self._truncate_for_llm(raw_text)
        word_count = len(content.split())
        is_thin = word_count < self.config.thin_content_threshold

        logger.info(
            "Parsed  %s — %d words%s",
            url,
            word_count,
            " [THIN CONTENT]" if is_thin else "",
        )

        return ScrapedPage(
            url=url,
            domain=domain,
            title=title,
            description=description,
            keywords=keywords,
            main_content=content,
            word_count=word_count,
            is_thin_content=is_thin,
            og_data=og_data,
        )

    # ── Extraction helpers ────────────────────────────────────────────────

    def _extract_title(self, soup: BeautifulSoup) -> str:
        """OG title > <title> tag > first <h1>."""
        og = soup.find("meta", property="og:title")
        if og and og.get("content"):
            return str(og["content"]).strip()
        if soup.title and soup.title.string:
            return soup.title.string.strip()
        h1 = soup.find("h1")
        if h1:
            return h1.get_text(strip=True)
        return ""

    def _extract_description(self, soup: BeautifulSoup) -> str:
        """OG description > meta[name=description]."""
        og = soup.find("meta", property="og:description")
        if og and og.get("content"):
            return str(og["content"]).strip()
        meta = soup.find("meta", attrs={"name": "description"})
        if meta and meta.get("content"):
            return str(meta["content"]).strip()
        return ""

    def _extract_keywords(self, soup: BeautifulSoup) -> list[str]:
        """Parse meta[name=keywords] into a list."""
        meta = soup.find("meta", attrs={"name": "keywords"})
        if not meta or not meta.get("content"):
            return []
        return [kw.strip() for kw in str(meta["content"]).split(",") if kw.strip()]

    def _extract_og_data(self, soup: BeautifulSoup) -> dict[str, str]:
        """Collect a curated set of Open Graph / article meta properties."""
        result: dict[str, str] = {}
        for key in self._OG_KEYS:
            tag = soup.find("meta", property=key)
            if tag and tag.get("content"):
                result[key] = str(tag["content"]).strip()
        return result

    def _extract_main_content(self, soup: BeautifulSoup) -> str:
        """
        Locate the best content container, strip noise subtrees, then
        return clean normalised plain text.

        Strategy
        --------
        1. Clone the full soup so the original is untouched.
        2. Decompose all noise tags (scripts, navs, footers…).
        3. Walk _CONTENT_SELECTORS in order; the first container with ≥ 20
           words wins.
        4. Fall back to <body> or the root if nothing matches.
        5. Normalise whitespace.
        """
        # Clone to avoid mutating the shared soup
        working = BeautifulSoup(str(soup), "html.parser")

        for tag in working.find_all(self._NOISE_TAGS):
            tag.decompose()

        container = None
        for selector in self._CONTENT_SELECTORS:
            try:
                candidate = working.select_one(selector)
            except Exception:
                continue
            if candidate:
                preview = candidate.get_text(separator=" ", strip=True)
                if len(preview.split()) >= 20:
                    container = candidate
                    break

        if container is None:
            container = working.find("body") or working

        raw = container.get_text(separator="\n", strip=True)
        return self._normalise_whitespace(raw)

    # ── Text utilities ────────────────────────────────────────────────────

    @staticmethod
    def _normalise_whitespace(text: str) -> str:
        """Collapse runs of spaces/tabs and limit consecutive blank lines to one."""
        text = re.sub(r"[ \t]+", " ", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()

    def _truncate_for_llm(self, text: str) -> str:
        """
        Hard-truncate to max_llm_chars.
        Appends a visible marker so the LLM knows the content was cut.
        """
        if len(text) <= self.config.max_llm_chars:
            return text
        logger.debug(
            "Truncating content: %d → %d chars", len(text), self.config.max_llm_chars
        )
        return (
            text[: self.config.max_llm_chars]
            + "\n\n[... content truncated for length ...]"
        )
