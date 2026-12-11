"""Keep what pi says aloud short: two sentences, the rest goes to the transcript in writing.

A long spoken answer is hard to follow, cannot be skimmed and cannot be taken back. The prompt asks
for one or two short sentences, but a model does not always keep that, so the cap is enforced in
code (off unless `meeting_room_short` is on for the workspace).

The one-question rule holds: when the reply ends with a question, that question is always the last
thing said, so the spoken part is the first sentence(s) plus the question, never the opening only.
What was not said is returned unchanged, in order, for the caller to write down. The text was
checked as a whole before it got here, and nothing is added or reworded, so no rule can be broken
by the cut.
"""

import re

MAX_SPOKEN_SENTENCES = 2
_SPLIT = re.compile(r"(?<=[.!?؟۔])\s+")
_QUESTION_END = ("?", "؟")


def cap(text: str, limit: int = MAX_SPOKEN_SENTENCES) -> tuple[str, str]:
    """(what to say, what to write instead). The second part is "" when nothing was cut."""
    sentences = [s for s in _SPLIT.split(text.strip()) if s]
    if limit < 1 or len(sentences) <= limit:
        return text.strip(), ""
    if sentences[-1].rstrip().endswith(_QUESTION_END):
        said = [*sentences[: limit - 1], sentences[-1]]
        written = sentences[limit - 1 : -1]
    else:
        said = sentences[:limit]
        written = sentences[limit:]
    return " ".join(said), " ".join(written)
