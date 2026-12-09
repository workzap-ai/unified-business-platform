"""One label for what a message is doing in the chat (pure: no database, no model).

pi had three separate guesses: `smalltalk` (brain mode), `graph.keyword_intent` (the generic
router) and `memory_rank.carry_query` (whether a message is a thin follow-up). This module puts
them behind one answer so the brain and the generic path read the same label:

* `greeting`      the WHOLE message is a greeting ("hi", "salam pi"); "Hi, my stock ..." is not.
* `casual`        the whole message is small talk (thanks, how are you, goodbye ...).
* `complaint`     the person complains (the generic router's markers).
* `correction`    the person says pi got something wrong ("no, I meant ...", "ghalat").
* `continuation`  a thin follow-up that only makes sense with the line before it ("and the price?").
* `new_topic`     anything else.

It decides nothing about what pi may say: it is a label, and every rule, gate and linter stays
where it was. Order matters: a greeting or social line is never read as a complaint, a complaint
is never read as a mere continuation.
"""

import re
from dataclasses import dataclass
from typing import Literal

from app.modules.pi import graph, memory_rank, smalltalk

Label = Literal["greeting", "casual", "complaint", "correction", "continuation", "new_topic"]

_CORRECTION = re.compile(
    r"^(?:no[, .!]+(?:i|that|it|not)\b|nope\b|not (?:that|what i)|that'?s (?:not|wrong|incorrect)|"
    r"that is (?:not|wrong|incorrect)|(?:i|we) (?:meant|said|never said)|i did(?:n'?t| not) say|"
    r"actually[, ]|wrong\b|you (?:got|have) (?:it|that) wrong|correction\b|"
    r"nahi[, ]+(?:main|mera|meri|mein|woh|wo|yeh|ye)\b|ghalat\b|galat\b|maine (?:ye|yeh|ye nahi|"
    r"nahi)\b|mera matlab)",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class TurnIntent:
    label: Label
    reason: str = ""


def _plain(text: str) -> str:
    return " ".join((text or "").replace("’", "'").split())


def classify(text: str, previous: list[str] | None = None) -> TurnIntent:
    """The label for `text`. `previous` is the person's earlier lines, newest last."""
    plain = _plain(text)
    if not plain:
        return TurnIntent("new_topic", "empty")
    fast = graph.keyword_intent(plain)
    if fast is not None and fast[0] == "greeting":
        return TurnIntent("greeting", "bare greeting")
    if smalltalk._BARE_GREETING.match(smalltalk._plain(plain) + " "):
        return TurnIntent("greeting", "bare greeting")
    if smalltalk.classify(plain) is not None:
        return TurnIntent("casual", "small talk")
    if fast is not None and fast[0] == "complaint":
        return TurnIntent("complaint", "complaint marker")
    if _CORRECTION.search(plain):
        return TurnIntent("correction", "correction cue")
    if previous and memory_rank.carry_query(plain, previous) != plain:
        return TurnIntent("continuation", "thin follow-up")
    return TurnIntent("new_topic")
