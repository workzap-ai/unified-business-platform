"""Does the text pi wrote about a meeting stay inside what the meeting said? (figures only)

A citation shows where an answer came from, not that the answer says what the line says. The
cheapest check that never needs another model call: every figure in the answer (a quantity, an
amount, a time, a count) must also appear in the lines it cites. A figure that appears nowhere
in the cited words was invented or misread, so the claim is not "stated". This is a code check,
not a prompt rule, and it only ever makes pi more careful: it can turn "stated" into "inferred"
or an answer into "not said in this meeting", never the other way round.

Figures are compared as digit strings: "5,000" equals "5000", and digits in other scripts (Urdu,
Arabic-Indic) count as the same digits. Numbers spoken as words are joined to digits before the
transcript is stored (`recording_routes.join_spoken_digits`), so a line normally holds digits; when
a transcript still holds a number word the check errs on the careful side.

Off by default: a workspace turns it on with `response_rules.brain.meeting_ground_figures`.
"""

import re
import unicodedata
from collections.abc import Iterable

FIGURE = re.compile(r"\d+(?:[.,]\d+)*", re.UNICODE)


def _digits(token: str) -> str:
    """The token with every digit in any script as 0-9 and separators removed."""
    out: list[str] = []
    for ch in token:
        if ch.isdigit():
            try:
                out.append(str(unicodedata.digit(ch)))
            except ValueError:
                continue
    return "".join(out)


def figures(text: str) -> list[str]:
    """The distinct figures in `text` as digit strings, in order of appearance."""
    seen: list[str] = []
    for match in FIGURE.finditer(text or ""):
        value = _digits(match.group(0)).lstrip("0") or "0"
        if value not in seen:
            seen.append(value)
    return seen


def unsupported_figures(text: str, sources: Iterable[str]) -> list[str]:
    """The figures of `text` that none of the `sources` contains."""
    have = set(figures(" ".join(sources)))
    return [f for f in figures(text) if f not in have]


def supported(text: str, sources: Iterable[str]) -> bool:
    return not unsupported_figures(text, sources)
