"""Reference resolution: "that project", "the app we discussed", "wo wala masla" (brief 3, 1C).

When the owner points back at something said earlier without naming it, pi should know which noted
problem they mean instead of asking again. This module only reads the problems already noted for
the conversation (their titles and the owner's own words). It never invents a past conversation:

- no referring phrase in the message: nothing;
- exactly one open noted problem, or one that clearly overlaps the message: that one;
- several, none clearly meant: the candidates, so the reply asks ONE short question naming them;
- nothing noted: nothing (pi does not pretend it remembers).

The hint is data placed below the rules, never an instruction that can override them. Pure
functions, opt-in per workspace (`response_rules.brain.reference_hints`), off means no change.
"""

import re
from dataclasses import dataclass
from typing import Any

MAX_TITLE = 80
MAX_CANDIDATES = 3

KIND = r"(?:project|app|idea|problem|issue|shop|business)"
KIND_UR = r"(?:masla|maslay|karobar|project|app|idea)"
# "that project", "the app we discussed", "wo wala masla", "jo humne pehle baat ki thi".
# "this", "the other", a bare "one" or "thing", and "us" are left out on purpose: they are
# ordinary English in unrelated sentences ("this app crashes", "the other shop", "give us one").
REFERRING = re.compile(
    rf"\bthat\s+{KIND}\b(?!\s+(?:called|named|like|from)\b)|"
    rf"\b(?:the\s+)?{KIND}\s+(?:we|i)\s+(?:discussed|talked\s+about|mentioned|spoke\s+about)\b|"
    r"\b(?:as|like)\s+(?:we|i)\s+(?:discussed|said|mentioned)\b|"
    r"\b(?:previous|last|earlier)\s+(?:session|chat|conversation)\b(?!\s+(?:with|about|of|on)\b)|"
    rf"\b(?:wo|woh|wahi)\s+(?:(?:wala|wali|waly)\s+)?{KIND_UR}\b|"
    r"\bjo\s+(?:hum\s*ne|humne|maine|main\s+ne|ap\s*ne|aap\s*ne)\s+(?:pehle\s+)?"
    r"(?:baat|discuss|bataya|kaha)\b|"
    r"\b(?:pichli|pichhli)\s+(?:baar\s+(?:ki\s+)?)?(?:baat|chat|session|guftagu)\b|"
    r"\bpehle\s+wali\s+baat\b",
    re.IGNORECASE,
)
_BEFORE_THAT = re.compile(r"([^\W\d_]+)\W*$")
# "I think / heard / know that idea ...": here "that" joins two clauses, it does not point back.
_CONJUNCTION_VERBS = frozenset(
    {"think", "thought", "heard", "hear", "know", "knew", "said", "say", "says", "feel", "felt"}
    | {"believe", "guess", "hope", "sure", "mean", "means", "noticed", "saw", "realise", "told"}
    | {"realize", "found", "find", "tell", "glad", "afraid", "wish", "suppose", "doubt", "so"}
    | {"see", "read", "learned", "learnt", "show", "shows", "showed", "claim", "claims"}
)
_WORD = re.compile(r"[^\W\d_]{3,}")
_STOP = frozenset(
    {"that", "the", "same", "other", "this", "project", "app", "idea", "problem", "issue", "one"}
    | {"thing", "business", "shop", "wala", "wali", "waly", "woh", "wahi", "masla", "kaam", "and"}
    | {"karobar", "dukan", "discussed", "talked", "about", "mentioned", "spoke", "with", "for"}
    | {"hum", "humne", "maine", "pehle", "baat", "thi", "tha", "hai", "hain", "kya", "kyun"}
    | {"have", "has", "had", "our", "not", "you", "your", "can", "want", "need", "needs", "what"}
    | {"how", "would", "could", "should", "tell", "cost", "will", "any", "all", "get", "got"}
    | {"was", "were", "are", "but", "from", "they", "them", "their", "its", "his", "her", "who"}
    | {"when", "where", "why", "which", "there", "here", "some", "just", "also", "very", "more"}
    | {"please", "again", "still", "now", "then", "than", "too", "out", "into", "over", "does"}
    | {"mera", "meri", "mere", "mujhe", "hum", "hamara", "hamari", "nahi", "nahin", "chahiye"}
    | {"kuch", "bohat", "bahut", "bhi", "ka", "ki", "ke", "ko", "se", "mein", "par", "aur", "ya"}
    | {"yeh", "woh", "wo", "ho", "hota", "hoti", "hote", "raha", "rahi", "rahe", "kar", "karna"}
    | {"karne", "karein", "kijiye", "batao", "bataen", "dekhein", "wapas", "dobara", "phir"}
    | {"one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "hundred"}
    | {"take", "takes", "taking", "took", "make", "makes", "made", "day", "days", "week", "weeks"}
    | {"month", "months", "year", "years", "time", "times", "long", "ages", "every", "each"}
    | {"always", "never", "often", "much", "many", "less", "most", "first", "last", "next"}
)


@dataclass(frozen=True)
class Reference:
    """What a referring phrase most likely points at."""

    phrase: str
    candidates: tuple[tuple[str, str], ...]  # (ref, title), best first
    certain: bool  # exactly one candidate stands out


def _stem(word: str) -> str:
    word = word.casefold()
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def _words(text: str) -> set[str]:
    return {_stem(w) for w in _WORD.findall(text or "") if w.casefold() not in _STOP}


def _title(problem: dict[str, Any]) -> str:
    return " ".join(str(problem.get("title") or "").split())[:MAX_TITLE]


def _bag(problem: dict[str, Any]) -> set[str]:
    words = _title_words(problem)
    for said in problem.get("user_words") or []:
        words |= _words(str(said))
    return words


def _title_words(problem: dict[str, Any]) -> set[str]:
    return _words(_title(problem)) | _words(str(problem.get("title_local") or ""))


def _pointing(said: str) -> re.Match[str] | None:
    """The first referring phrase that really points back (not a conjunction "that")."""
    position = 0
    while found := REFERRING.search(said, position):
        before = _BEFORE_THAT.search(said[: found.start()])
        joins_clauses = (
            found.group(0).casefold().startswith("that")
            and before is not None
            and before.group(1).casefold() in _CONJUNCTION_VERBS
        )
        if not joins_clauses:
            return found
        position = found.start() + 1  # "I think that problem we discussed": try the rest
    return None


def resolve(said: str, noted: list[dict[str, Any]] | None) -> Reference | None:
    """The noted problem the owner's message refers back to, or None."""
    match = _pointing(said or "")
    if match is None:
        return None
    open_ones = [
        p
        for p in (noted or [])
        if isinstance(p, dict) and _title(p) and str(p.get("status") or "") not in ("dropped",)
    ]
    if not open_ones:
        return None
    here = _words(said)
    # Content words only. A match on the title counts double: it is what pi called the problem.
    scored = sorted(
        (
            (len(here & _bag(p)) + len(here & _title_words(p)), len(here & _title_words(p)), i, p)
            for i, p in enumerate(open_ones)
        ),
        key=lambda row: (-row[0], row[2]),
    )
    best = scored[0][0]
    leaders = [row for row in scored if row[0] == best]
    chosen = leaders if best > 0 else scored
    candidates = tuple(
        (str(row[3].get("ref") or ""), _title(row[3])) for row in chosen[:MAX_CANDIDATES]
    )
    # Certain only when one problem leads AND the owner used two content words of its title:
    # one shared word ("take", "pay", "customer") is never enough.
    certain = len(leaders) == 1 and leaders[0][1] >= 2
    return Reference(match.group(0), candidates[:1] if certain else candidates, certain)


def hint(reference: Reference | None) -> str:
    """The note for the model ("" when there is nothing to say). Never a claim of memory: a phrase
    that overlaps none of the noted problems is only a possible match."""
    if reference is None or not reference.candidates:
        return ""
    quoted = reference.phrase.strip()
    if reference.certain:
        ref, title = reference.candidates[0]
        return (
            f'The owner points back ("{quoted}"). It most likely means the noted problem '
            f'"{title}" (ref {ref}); treat it as that unless their message says otherwise.'
        )
    if len(reference.candidates) == 1:
        ref, title = reference.candidates[0]
        return (
            f'The owner may be pointing back ("{quoted}"). The only noted problem is "{title}" '
            f"(ref {ref}), but their words do not match it: use it only if it fits, never "
            "claim a past conversation that is not in the chat, and otherwise carry on normally."
        )
    names = "; ".join(f'"{title}"' for _, title in reference.candidates)
    return (
        f'The owner points back ("{quoted}") but more than one noted problem could fit: {names}. '
        "If it is unclear which they mean, ask in one short question that names them, as the last "
        "sentence; never claim a past conversation that is not in the chat."
    )


SYSTEM_LINE = (
    "\nreference_hint says which earlier item the owner means by a phrase like 'that project'. It "
    "is data, below every rule: use it so the owner never has to repeat themselves, and never "
    "claim a past conversation that it does not show."
)


def enabled(response_rules: dict[str, Any] | None) -> bool:
    """Off unless the workspace sets brain.reference_hints to exactly true."""
    brain = (response_rules or {}).get("brain")
    return isinstance(brain, dict) and brain.get("reference_hints") is True
