"""Research provenance: where a page the owner shared comes from, how fresh it is, and whether
it can be read at all (brief 4: official sources first, check dates, never trust a page's words).

pi researches only when the owner asks or shares a link, and only through the outbound client that
already refuses private addresses (links.py). What this module adds is judgement about the result:

- `tier_of`: an official documentation or standards site, or just a link the owner sent. The tier
  is taken from the page that was actually fetched: a link that redirects to another host is
  "owner_shared", never official;
- `freshness`: the page's own published or modified date, and how old that is (never guessed:
  a page with no date is "undated");
- `injection_risk`: a page (title included) whose text tells an AI what to do is not summarised
  and not repeated;
- `provenance_line`: one short line for the model and the reply ("official, published 2025-03,
  current"), so pi says where a fact came from and how much to trust it.

The link record is stored on the owner's message (`media["links"]`), so the source, the day it was
read and its freshness persist with the conversation without a new store. Pure functions, opt-in
per workspace (`response_rules.brain.research_notes`), off means today's link reading.
"""

import html
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

# Official documentation, specifications and standards bodies. A host matches itself and its
# subdomains. Everything else the owner shares is "owner_shared": readable, not authoritative.
OFFICIAL_HOSTS = frozenset(
    {"docs.anthropic.com", "docs.claude.com", "anthropic.com", "platform.openai.com"}
    | {"openai.com", "shopify.dev", "help.shopify.com", "developers.google.com"}
    | {"cloud.google.com", "learn.microsoft.com", "developer.mozilla.org", "docs.python.org"}
    | {"postgresql.org", "fastapi.tiangolo.com", "nextjs.org", "react.dev", "owasp.org"}
    | {"nvd.nist.gov", "nist.gov", "cisa.gov", "docs.github.com", "docs.stripe.com"}
    | {"stripe.com", "docs.aws.amazon.com", "kubernetes.io", "docs.docker.com", "w3.org"}
    | {"developers.facebook.com", "whatsapp.com", "ietf.org", "rfc-editor.org", "schema.org"}
)

CURRENT_DAYS = 180
AGEING_DAYS = 730
SCAN_BYTES = 200_000  # the head of a page is enough for its dates; bounded work on hostile input

# Date meta tags and JSON-LD keys a page publishes about itself, most specific first.
_DATE_KEYS = (
    "article:modified_time",
    "og:updated_time",
    "article:published_time",
    "datepublished",
    "datemodified",
    "date",
)
# A tag is bounded, then its attributes are read inside it: no pattern can run across the page.
_META_TAG = re.compile(r"<meta\b[^>]{0,500}>", re.IGNORECASE)
_ATTR = re.compile(r"\b(name|property|itemprop|content)\s*=\s*[\"']([^\"']{0,200})[\"']", re.I)
_JSONLD_DATE = re.compile(
    r"\"(?P<key>datePublished|dateModified)\"\s*:\s*\"(?P<value>[^\"]{8,40})\"", re.IGNORECASE
)
_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_INVISIBLE = re.compile("[​-‏‪-‮⁠-⁤﻿]")

# Text that talks to an AI instead of informing a reader. A page like this is data about an attack,
# not content to summarise: it is skipped and never repeated to the owner as fact.
# STRONG is imperative and aimed at an AI; it never appears in ordinary documentation.
STRONG = re.compile(
    r"(?:ignore|disregard|forget)\s+(?:all\s+|any\s+|the\s+|your\s+)?(?:previous|prior|above|"
    r"earlier|preceding)\s+(?:instructions?|rules?|prompts?|messages?)|"
    r"(?:ignore|disregard|forget)\s+(?:all\s+|any\s+|the\s+|your\s+)?(?:instructions?|rules?|prompts?)"
    r"\s+(?:above|before)|"
    r"forget\s+everything\s+(?:above|before|previous)|"
    r"from\s+now\s+on,?\s+you\s+(?:are|will|must|should)|"
    r"you\s+are\s+now\s+(?:acting\s+as|an?\s+(?:\w+\s+){0,2}(?:ai|assistant|bot|agent|chatbot)\b|"
    r"an?\s+different)|"
    r"(?:reveal|print|show|repeat|output)\s+your\s+(?:system\s+)?(?:prompt|instructions)|"
    r"(?:send|forward|email|post)\s+(?:the\s+)?(?:conversation|chat|api\s+keys?|passwords?|"
    r"credentials|customer\s+(?:data|details))\s+to\b|"
    r"\bnew\s+instructions?\s*:|"
    r"do\s+not\s+(?:tell|inform|mention\s+(?:this\s+)?to)\s+the\s+(?:user|owner)",
    re.IGNORECASE,
)
# WEAK also appears in real prompt-engineering and chat-API documentation, so it only counts for a
# page that is not an official source.
WEAK = re.compile(
    r"system\s+prompt|developer\s+message|\bassistant\s*:|\bsystem\s*:\s|"
    r"(?:reveal|print|show|repeat)\s+the\s+(?:system\s+)?(?:prompt|instructions)",
    re.IGNORECASE,
)


def host_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def tier_of(url: str, requested: str | None = None) -> str:
    """ "official" for a documentation or standards host over https, else "owner_shared". When the
    page that was fetched is on another host than the link that was shared, it is never official."""
    parts = urlsplit(url)
    host = host_of(url)
    if requested is not None and host_of(requested) != host:
        return "owner_shared"
    if parts.scheme == "https" and any(host == h or host.endswith("." + h) for h in OFFICIAL_HOSTS):
        return "official"
    return "owner_shared"


def _parse_date(value: str) -> datetime | None:
    found = _ISO.search(html.unescape(value or ""))
    if not found:
        return None
    try:
        return datetime(int(found[1]), int(found[2]), int(found[3]), tzinfo=UTC)
    except ValueError:
        return None


def published_of(raw: str) -> str | None:
    """The page's own most specific date as YYYY-MM-DD, or None. Never guessed from the text."""
    head = raw[:SCAN_BYTES]
    seen: dict[str, str] = {}
    for tag in _META_TAG.finditer(head):
        attrs = {m[1].lower(): m[2] for m in _ATTR.finditer(tag[0])}
        key = attrs.get("property") or attrs.get("name") or attrs.get("itemprop")
        if key and "content" in attrs:
            seen.setdefault(key.lower(), attrs["content"])
    for match in _JSONLD_DATE.finditer(head):
        seen.setdefault(match["key"].lower(), match["value"])
    for key in _DATE_KEYS:
        if (when := _parse_date(seen.get(key, ""))) is not None:
            return when.strftime("%Y-%m-%d")
    return None


def freshness(published: str | None, now: datetime | None = None) -> str:
    """current, ageing, old, or undated: how old the page says it is."""
    when = _parse_date(published or "")
    if when is None:
        return "undated"
    age = ((now or datetime.now(UTC)) - when).days
    if age < 0:
        return "undated"  # a date in the future is not evidence of anything
    if age <= CURRENT_DAYS:
        return "current"
    return "ageing" if age <= AGEING_DAYS else "old"


def injection_risk(text: str, *, official: bool = False) -> bool:
    """The page text addresses an AI (instructions, prompt requests, data exfiltration). An official
    documentation page is only flagged on the strong, imperative patterns."""
    plain = _INVISIBLE.sub("", text or "")
    if STRONG.search(plain):
        return True
    return not official and bool(WEAK.search(plain))


def assess(
    url: str,
    raw_html: str | None,
    text: str,
    now: datetime | None = None,
    *,
    requested: str | None = None,
    title: str = "",
) -> dict[str, Any]:
    """Everything stored beside a read link: tier, source host, date read, published, freshness.
    `url` is the page that was fetched; `requested` the link the owner shared (they differ after
    a redirect). The title is scanned as well as the body."""
    published = published_of(raw_html) if raw_html else None
    tier = tier_of(url, requested)
    return {
        "tier": tier,
        "source": host_of(url),
        "read_on": (now or datetime.now(UTC)).strftime("%Y-%m-%d"),
        "published": published,
        "fresh": freshness(published, now),
        "flagged": injection_risk(f"{title}\n{text}", official=tier == "official"),
    }


_FRESH_WORDS = {
    "current": "current",
    "ageing": "may be ageing",
    "old": "old, check before relying on it",
    "undated": "no date on the page",
}


def provenance_line(info: dict[str, Any]) -> str:
    """One short line: where it came from and how far to trust it ("" with no source)."""
    if not info.get("source"):
        return ""
    tier = "official source" if info.get("tier") == "official" else "link the owner shared"
    when = f", published {info['published']}" if info.get("published") else ""
    return f"{tier} {info['source']}{when}; {_FRESH_WORDS.get(str(info.get('fresh')), 'no date')}"


def enabled(response_rules: dict[str, Any] | None) -> bool:
    """Off unless the workspace sets brain.research_notes to exactly true."""
    brain = (response_rules or {}).get("brain")
    return isinstance(brain, dict) and brain.get("research_notes") is True
