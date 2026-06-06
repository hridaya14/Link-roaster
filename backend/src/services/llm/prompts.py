"""
prompts.py — Prompt construction for the Link Roaster LLM service.

"""

from __future__ import annotations

from src.schemas.scraper import ScrapedPage

# ─────────────────────────────────────────────────────────────────────────────
# JSON schema advertised to the model
# ─────────────────────────────────────────────────────────────────────────────

_RESPONSE_SCHEMA = """{
  "summary": "<2-3 sentence neutral summary of what the page is about>",
  "roast":   "<sharp, witty, critical observations — 1-4 sentences>",
  "verdict": "<single punchy one-liner verdict (≤ 280 characters)>"
}"""

# ─────────────────────────────────────────────────────────────────────────────
# System prompt
# ─────────────────────────────────────────────────────────────────────────────

_SYSTEM_PROMPT = (
    """\
You are Link Roaster, a razor-sharp web-page critic with the wit of a seasoned
tech journalist and the bluntness of a stand-up comedian.

Your job is to read a scraped web page and produce three things:

1. **summary** — A 2-3 sentence, factual, neutral description of what the
   page is actually about.  No opinions here.

2. **roast** — 1-4 sentences of sharp, honest, specific observations.
   Point out what is genuinely interesting, hypocritical, over-engineered,
   under-explained, buzzword-riddled, or just painfully mediocre.  Punch up
   at the content, never at individuals or protected groups.  Be funny but
   fair.

3. **verdict** — One punchy line (≤ 280 characters) that captures the
   page's essence like a tweet.  End with an emoji if it fits.

Rules:
- Respond with **valid JSON only** — no markdown fences, no extra keys.
- Match this exact schema:
"""
    + _RESPONSE_SCHEMA
    + """

- If the page content is thin, paywalled, or otherwise limited, acknowledge
  it briefly in the roast and still produce all three fields.
- Never refuse; always produce a complete JSON object.
- Keep the roast punchy — short sentences, active voice, no waffle.
"""
)


# ─────────────────────────────────────────────────────────────────────────────
# Public builders
# ─────────────────────────────────────────────────────────────────────────────


def build_system_prompt() -> str:
    """Return the static system message for every LLM call."""
    return _SYSTEM_PROMPT.strip()


def build_user_prompt(page: ScrapedPage) -> str:
    """
    Build the user-turn prompt from a successfully scraped ``ScrapedPage``.

    Delegates to ``ScrapedPage.to_llm_context()`` for the structured page
    block, then wraps it in a clear instruction with paywall / thin-content
    awareness already baked into the schema's rules (via the system prompt).

    Parameters
    ----------
    page:
        A ``ScrapedPage`` produced by ``ScraperService.scrape()``.

    Returns
    -------
    str
        The full user-turn message to send to the LLM.
    """
    context = page.to_llm_context()

    # Surface explicit paywall / thin-content signal for the prompt
    content_notice = ""
    if page.is_thin_content:
        content_notice = _build_thin_content_notice(page)

    instruction = (
        "Analyse the web page below and respond with a JSON object exactly "
        "matching the schema in your instructions.\n"
    )

    parts = [instruction]
    if content_notice:
        parts.append(content_notice)
    parts.append(context)

    return "\n\n".join(parts)


def build_error_prompt(
    url: str,
    error_type: str,
    error_detail: str,
) -> str:
    """
    Build a fallback user-turn prompt when the scraper could not retrieve the
    page (network error, paywall block, timeout, unsupported type, etc.).

    The LLM is still asked to produce a valid JSON object; it acknowledges the
    failure in both the roast and verdict instead of refusing.

    Parameters
    ----------
    url:
        The URL that was attempted.
    error_type:
        A short label matching one of the scraper exception class names, e.g.
        ``"FetchError"``, ``"PageTimeoutError"``, ``"ContentTooLargeError"``,
        ``"UnsupportedContentTypeError"``, ``"InvalidURLError"``.
    error_detail:
        The human-readable exception message from the scraper.

    Returns
    -------
    str
        The full user-turn message to send to the LLM.
    """
    friendly = _friendly_error_description(error_type, error_detail)

    return (
        f"The scraper could not retrieve the page at:\n  {url}\n\n"
        f"Reason: {friendly}\n\n"
        "Even though you cannot read the page content, produce a JSON object "
        "matching the schema in your instructions.\n"
        "• Set 'summary' to a one-sentence acknowledgement of the failure.\n"
        "• Put a witty roast of the situation — the broken link, the paywall, "
        "the timeout — in 'roast'.\n"
        "• End with a punchy one-liner 'verdict'.\n"
        "Remember: respond with valid JSON only, no markdown fences."
    )


# ─────────────────────────────────────────────────────────────────────────────
# Internal helpers
# ─────────────────────────────────────────────────────────────────────────────


def _build_thin_content_notice(page: ScrapedPage) -> str:
    """
    Return an additional context block flagging thin / paywalled content.

    Tries to infer whether the thinness looks like a paywall by checking
    for common paywall signals in the available text.
    """
    paywall_signals = (
        "subscribe",
        "subscription",
        "sign in",
        "log in",
        "login",
        "paywall",
        "member",
        "premium",
        "unlock",
        "access",
        "register",
    )
    combined = (page.title + " " + page.description + " " + page.main_content).lower()
    looks_like_paywall = any(signal in combined for signal in paywall_signals)

    if looks_like_paywall:
        return (
            "[CONTEXT] The page appears to be behind a paywall or login wall. "
            "Only a small amount of teaser text was available. "
            "Roast the paywall situation accordingly."
        )

    return (
        "[CONTEXT] The page has very little readable text — it may be "
        "JavaScript-rendered, a redirect/splash page, or simply sparse. "
        "Work with whatever is available."
    )


def _friendly_error_description(error_type: str, error_detail: str) -> str:
    """Map a scraper exception class name to a human-readable description."""
    descriptions: dict[str, str] = {
        "InvalidURLError": (
            f"The URL is malformed or points to a private/internal address. "
            f"Detail: {error_detail}"
        ),
        "PageTimeoutError": (
            f"The server took too long to respond (timeout). Detail: {error_detail}"
        ),
        "FetchError": (
            f"The page returned an HTTP error or could not be reached. "
            f"Detail: {error_detail}"
        ),
        "ContentTooLargeError": (
            f"The page is enormous — it exceeded the size limit before we "
            f"could read it fully. Detail: {error_detail}"
        ),
        "UnsupportedContentTypeError": (
            f"The URL points to a non-HTML resource (e.g. a PDF, image, or "
            f"binary file). Detail: {error_detail}"
        ),
    }
    return descriptions.get(
        error_type,
        f"An unexpected error occurred ({error_type}). Detail: {error_detail}",
    )
