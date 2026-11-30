"""Three small offline measurements the roadmap needs before any smarter model change can be judged
(docs/pi-saas/pi-intelligence-roadmap.md, section 5). Pure functions: no database, no model, no
network, no spend.

* `wer` / `cer` / `wrong_script_rate`: how well speech-to-text wrote what was said, for Urdu, Roman
  Urdu and mixed speech (live rooms showed Urdu written in Hindi and Russian letters).
* `position_flip_rate`: how often a judge changes its verdict when the two answers swap places
  (a judge that flips is measuring the position, not the answers).
* `cost_per_resolution`: the honest unit cost; cost per contact flatters deflection.

Nothing here decides a release; each returns numbers for a person to read.
"""

import re
import unicodedata
from collections.abc import Sequence

_NOT_WORD = re.compile(r"[^\w]+", re.UNICODE)
# letters of scripts nobody writes in these calls (same set the live room guard uses)
_FOREIGN = re.compile("[ऀ-ॿЀ-ӿͰ-Ͽ一-鿿฀-๿가-힯]")


def normalise(text: str) -> list[str]:
    """Words for comparison: NFKC, lower case, no punctuation. Urdu and Latin words are kept."""
    folded = unicodedata.normalize("NFKC", text).lower()
    return [w for w in _NOT_WORD.sub(" ", folded).split() if w]


def _distance(a: Sequence[str], b: Sequence[str]) -> int:
    """Edit distance over two sequences (words or characters)."""
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        current = [i]
        for j, y in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (x != y)))
        previous = current
    return previous[-1]


def wer(reference: str, hypothesis: str) -> float | None:
    """Word error rate; None when the reference has no words (nothing to be wrong about)."""
    ref, hyp = normalise(reference), normalise(hypothesis)
    if not ref:
        return None
    return _distance(ref, hyp) / len(ref)


def cer(reference: str, hypothesis: str) -> float | None:
    """Character error rate over the same normalised text (spaces kept as one)."""
    ref, hyp = " ".join(normalise(reference)), " ".join(normalise(hypothesis))
    if not ref:
        return None
    return _distance(list(ref), list(hyp)) / len(ref)


def wrong_script_rate(transcripts: Sequence[str]) -> float:
    """Share of transcripts mostly in a script nobody here uses (over 30% of their letters)."""
    if not transcripts:
        return 0.0
    bad = 0
    for text in transcripts:
        letters = [c for c in text if c.isalpha()]
        if letters and len(_FOREIGN.findall(text)) / len(letters) > 0.3:
            bad += 1
    return bad / len(transcripts)


def position_flip_rate(verdicts: Sequence[tuple[str, str]]) -> float | None:
    """Each pair is (verdict with answer A first, verdict with the two swapped), both naming the
    same underlying answer ("a" or "b" in the ORIGINAL naming). A consistent judge names the same
    answer both times. None when there are no pairs."""
    if not verdicts:
        return None
    return sum(1 for first, swapped in verdicts if first != swapped) / len(verdicts)


def cost_per_resolution(
    total_cost: float, conversations: int, resolved: int
) -> dict[str, float | None]:
    """Cost per contact and per resolved conversation. `resolved` means the person's problem was
    handled end to end (the caller decides how it is counted); None when a divisor is zero."""
    per_contact = total_cost / conversations if conversations > 0 else None
    per_resolution = total_cost / resolved if resolved > 0 else None
    return {"per_contact": per_contact, "per_resolution": per_resolution}
