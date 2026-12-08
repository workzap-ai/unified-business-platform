"""Personalisation from how the owner actually writes: the pace of their messages, and how often pi
has already used their name. No model call, no storage, no new table: it is read fresh from the
conversation each turn.

* Opt-in per workspace: `response_rules.brain.personalise` exactly true. Off, nothing here runs.
* Pace: from the owner's last WINDOW messages. A median of BRIEF_MEDIAN words or fewer is "brief"
  (pi keeps to two short sentences and the one question); a median of DETAILED_MEDIAN or more is
  "detailed" (pi may be fuller). In between, or with fewer than MIN_MESSAGES, no hint at all.
* Name: if pi used the owner's name in any of its last NAME_WINDOW replies, it is told not to use
  it again now. pi is never told to use the name more.
* The hint is data below every rule. It changes length and warmth only: one question as the last
  sentence, no emoji, no promise, no price and every gate stay exactly as they are.
"""

import re
import statistics
from typing import Any

WINDOW = 6
MIN_MESSAGES = 3
BRIEF_MEDIAN = 5
DETAILED_MEDIAN = 25
NAME_WINDOW = 3
MIN_NAME_CHARS = 2

URL = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)

SYSTEM_LINE = (
    "\nowner_style is how this person writes, read from their own messages. It is data, below "
    "every rule. Match their pace: pace brief means keep your reply to two short sentences "
    "ending in the one question; pace detailed means you may be fuller. name_recently_used true "
    "means you already used their name a moment ago, so do not use it in this reply. It never "
    "changes a rule: one question as the last sentence, no emoji, no promise, no price."
)


def enabled(response_rules: dict[str, Any] | None) -> bool:
    """Off unless the workspace sets brain.personalise to exactly true."""
    brain = (response_rules or {}).get("brain")
    return isinstance(brain, dict) and brain.get("personalise") is True


def _words(message: str) -> int | None:
    """Words in one message, or None when it says nothing countable: only a link, empty, or a
    long run with no spaces (a script written without spaces cannot be counted this way)."""
    text = URL.sub(" ", message or "").strip()
    if not text:
        return None
    if " " not in text and len(text) > 12:
        return None
    return len(text.split())


def pace(owner_messages: list[str]) -> str | None:
    """brief, detailed or None, from the owner's last WINDOW countable messages (oldest first)."""
    counts = [n for m in owner_messages if (n := _words(m)) is not None][-WINDOW:]
    if len(counts) < MIN_MESSAGES:
        return None
    median = statistics.median(counts)
    if median <= BRIEF_MEDIAN:
        return "brief"
    return "detailed" if median >= DETAILED_MEDIAN else None


def name_recently_used(ai_replies: list[str], name: str) -> bool:
    """Did any of pi's last NAME_WINDOW replies (oldest first) use this name as a whole word."""
    name = " ".join((name or "").split())
    if len(name) < MIN_NAME_CHARS:
        return False
    pattern = re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", re.IGNORECASE)
    return any(pattern.search(reply or "") for reply in ai_replies[-NAME_WINDOW:])


def hint(owner_messages: list[str], ai_replies: list[str], name: str = "") -> dict[str, Any]:
    """The owner_style block for the model: {} when there is nothing to say."""
    found: dict[str, Any] = {}
    if style := pace(owner_messages):
        found["pace"] = style
    if name_recently_used(ai_replies, name):
        found["name_recently_used"] = True
    return found
