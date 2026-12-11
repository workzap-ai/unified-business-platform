"""Which remembered records a model call should see first (pure: no database, no model).

`shared_memory` hands a model about 1,800 characters of what pi knows about a customer. Until now
the records went in a fixed order (facts, problems, corrections ... messages) and the block was cut
from the END, so a long history lost exactly the records that were not at the top of that list,
whatever the owner had just asked. Long-term memory work (LongMemEval, ICLR 2025) names the same
weak spots: finding the one buried fact, joining facts from different sessions, knowing WHEN
something was said, preferring the newer value over the older one, and not mistaking a guess for
something the person said.

`order` ranks the records for the owner's latest message, with rules a person can read:

* a record that shares the message's rarer words comes first (rare words count more than "the");
  a word spelled a little differently still counts, for less (trigram overlap, as Postgres'
  pg_trgm measures it, done here because the records are already in hand and need no new query);
* what the owner said or confirmed outranks a derived reading, which outranks a pi guess;
* a correction and a stated fact outrank a stored message or file name;
* a newer record beats an older one with the same words (a small bonus, never enough to beat a
  clearly more relevant record);
* the same thing said twice is kept once (the better ranked one).

It never drops a record by itself and never changes one: it only decides the order, so the cap in
`shared_memory._fit` removes the LEAST useful records. With no message it keeps the old order.
Everything here is data handling; the rules about what pi may say stay where they were.
"""

import functools
import math
import re
from collections import Counter
from collections.abc import Sequence
from datetime import date
from typing import Any

from app.modules.pi import memory_concepts

WORD = re.compile(r"\w+", re.UNICODE)
# words that say nothing about which record matters (English, plus common Roman Urdu glue words)
STOP = frozenset(
    "a an and are as at be been but by can did do does for from had has have he her his how i if "
    "in "
    "is it its me my of on or our she so that the their them they this to was we were what when "
    "where which who why will with you your about again also just not now than then there too very "
    "hai hain ka ki ke ko se mein me par pe aur ya kya kyun kyu kab kahan kaun ye yeh wo woh hum "
    "main mera meri mere aap apna apni apne tha thi the hoga hogi nahi nahin bhi to toh".split()
)
STATUS_WEIGHT = {
    "owner_said": 1.0,
    "confirmed": 1.0,
    "remembered": 0.9,
    "stored": 0.5,
    "derived": 0.5,
    "pi_inferred": 0.3,
    "page_read": 0.3,
}
SOURCE_WEIGHT = {
    "corrections": 0.5,
    "facts": 0.4,
    "problems": 0.3,
    "decisions": 0.3,
    "rejections": 0.3,
    "solutions": 0.2,
    "tried": 0.2,
    "files": 0.1,
    "messages": 0.0,
}
# kinds that are promises or things still to be done: an open loop is worth raising even when the
# person's latest words share nothing with it ("good morning" does not mention the sheet)
OPEN_KINDS = frozenset({"next_step", "commitment", "action"})
OPEN_BOOST = 1.5
OPEN_MAX = 3  # at most this many open loops are pushed up at once
# words that mean "the thing we were just talking about": the line before gives them their meaning
POINTERS = frozenset(
    "it its that this those these they them wahi wo woh yeh ye isi uska uski uske iska iski iske "
    "unka unki unke aur and also".split()
)
CARRY_MIN_WORDS = 3  # a message with this few content words cannot stand alone
CARRY_MAX_WORDS = 5  # ...or this few when it points back ("that", "wahi")
RELEVANCE = 4.0  # how much matching the message weighs next to status and source
RECENT = 0.25  # the most a newer date can add
SAME = 0.85  # share of words two records must share to be the same thing said twice
SAME_SIZE = 0.6  # and the shorter one must be at least this share of the longer one
CONCEPT = 0.6  # a word that meets a record only by meaning (memory_concepts), below a real match
FUZZY_MIN = 0.5  # trigram overlap at which two different spellings count as one word
FUZZY_LEN = 4  # shorter words are never matched loosely ("hai" must not meet "hain")


_DOUBLE = re.compile(r"([a-z])\1+")


def fold(word: str) -> str:
    """Roman Urdu has no fixed spelling ("dukaan" / "dukan", "kapray" / "kapre", "zaroorat" /
    "zarurat"): a Latin word is folded so the spellings meet (research 2026-12-01: lexical
    matching is what Roman Urdu breaks). "oo" and "ee" become "u" and "i", other doubled letters
    become one, "ay" at the end becomes "e". Urdu script and digits are left alone."""
    if not word.isascii() or not word.isalpha():
        return word
    word = _DOUBLE.sub(r"\1", word.replace("oo", "u").replace("ee", "i"))
    if len(word) > 3 and word.endswith("ay"):
        word = word[:-2] + "e"
    return word


def stem(word: str) -> str:
    """A crude stem so "orders" matches "order" and "delivered" matches "delivering", after
    folding Roman Urdu spellings together."""
    word = fold(word)
    for tail in ("ing", "ed", "es", "s"):
        if len(word) > len(tail) + 3 and word.endswith(tail):
            return word[: -len(tail)]
    return word


def tokens(text: str) -> list[str]:
    return [
        stem(w)
        for w in (m.lower() for m in WORD.findall(text or ""))
        if (len(w) > 1 or w.isdigit()) and w not in STOP
    ]


def _grams(word: str) -> set[str]:
    padded = f"  {word} "  # pg_trgm pads a word with two spaces in front and one behind
    return {padded[i : i + 3] for i in range(len(padded) - 2)}


def trigram_similarity(a: str, b: str) -> float:
    """Shared three-letter pieces over all pieces, 0 to 1 (as pg_trgm's similarity() measures)."""
    grams_a, grams_b = _grams(a), _grams(b)
    return len(grams_a & grams_b) / len(grams_a | grams_b)


def _loose(word: str) -> bool:
    return len(word) >= FUZZY_LEN and word.isascii() and word.isalpha()


def credit(word: str, vocabulary: set[str]) -> float:
    """1.0 when `word` is in `vocabulary`; otherwise how closely a Latin word of similar length
    and the same first letter is spelled to it (below 1.0, so exact always wins); else 0."""
    if word in vocabulary:
        return 1.0
    if not _loose(word):
        return 0.0
    best = 0.0
    for other in vocabulary:
        if other[:1] == word[:1] and _loose(other) and abs(len(other) - len(word)) <= 2:
            near = trigram_similarity(word, other)
            if near >= FUZZY_MIN:
                best = max(best, near)
    return best


@functools.cache
def _concepts() -> dict[str, frozenset[int]]:
    return memory_concepts.build(stem)


def meaning_credit(word: str, vocabulary: set[str]) -> float:
    """CONCEPT when `word` and a word of `vocabulary` name the same business concept ("vendor"
    and "supplier", "spend" and "budget"); else 0. Used only when the spelling did not match."""
    index = _concepts()
    mine = index.get(word)
    if not mine:
        return 0.0
    return CONCEPT if any(index.get(other, frozenset()) & mine for other in vocabulary) else 0.0


def _similar(a: set[str], b: set[str]) -> bool:
    if not (a and b) or min(len(a), len(b)) / max(len(a), len(b)) < SAME_SIZE:
        return False  # a short record inside a long one is its own record
    return len(a & b) / min(len(a), len(b)) >= SAME


def carry_query(text: str, previous: Sequence[str]) -> str:
    """`text` with the owner's line before it added when `text` alone is too thin to search with:
    a short follow-up ("and how much does that cost", "wahi wala?") means what they just talked
    about. Returns `text` unchanged when it can stand alone or there is no earlier line."""
    if not previous:
        return text
    own = tokens(text)
    words = {w.lower() for w in WORD.findall(text or "")}
    thin = len(own) <= CARRY_MIN_WORDS or (bool(words & POINTERS) and len(own) <= CARRY_MAX_WORDS)
    return f"{previous[-1]} {text}".strip() if thin else text


def _is_open(record: dict[str, Any]) -> bool:
    return str(record.get("kind") or "") in OPEN_KINDS and str(record.get("status") or "") in (
        "owner_said",
        "confirmed",
        "remembered",
    )


def order(
    records: Sequence[dict[str, Any]], query: str = "", *, loops: bool = False
) -> list[dict[str, Any]]:
    """The records, most useful first for `query`. Without a query they stay in their own order.
    With `loops`, up to OPEN_MAX stated promises and next steps are lifted so they are raised even
    when the query shares no word with them."""
    items = list(records)
    asked = set(tokens(query))
    if len(items) < 2 or not (asked or loops):
        return items
    if not asked:  # nothing to match: only the open loops move, to the front, the rest keep order
        loops_first = [r for r in items if _is_open(r)][:OPEN_MAX]
        return loops_first + [r for r in items if not any(r is x for x in loops_first)]
    words = [set(tokens(str(r.get("text") or ""))) for r in items]
    near = [{w: credit(w, ws) or meaning_credit(w, ws) for w in asked} for ws in words]
    seen = Counter(w for row in near for w, c in row.items() if c > 0)
    total = len(items)
    # rare words weigh more: a word in every record tells nothing, a word in one is a pointer
    idf = {w: math.log(1 + total / seen[w]) if seen[w] else 0.0 for w in asked}
    weight = sum(idf.values()) or 1.0
    newest = max((str(r.get("at") or "") for r in items), default="")
    scored: list[tuple[float, int]] = []
    for i, record in enumerate(items):
        match = sum(idf[w] * c for w, c in near[i].items()) / weight
        score = (
            RELEVANCE * match
            + STATUS_WEIGHT.get(str(record.get("status") or ""), 0.4)
            + SOURCE_WEIGHT.get(str(record.get("source") or ""), 0.0)
        )
        score += RECENT * _recency(str(record.get("at") or ""), newest)
        if loops and _is_open(record):
            score += OPEN_BOOST
        scored.append((score, i))
    scored.sort(key=lambda pair: (-pair[0], pair[1]))
    kept: list[int] = []
    for _, i in scored:
        if not any(_similar(words[i], words[j]) for j in kept):  # said twice: keep the better one
            kept.append(i)
    return [items[i] for i in kept]


def _recency(at: str, newest: str) -> float:
    """1.0 for the newest date in the block, 0 after a year or for a record with no date."""
    if len(at) < 10 or len(newest) < 10:
        return 0.0
    try:
        days = (date.fromisoformat(newest[:10]) - date.fromisoformat(at[:10])).days
    except ValueError:
        return 0.0
    return max(0.0, 1.0 - days / 365)
