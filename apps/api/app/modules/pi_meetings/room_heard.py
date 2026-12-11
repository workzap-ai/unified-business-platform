"""What was actually heard when pi was cut off mid-reply.

pi plans a reply, then plays it a piece of audio at a time. When a person talks over it, only the
first part was heard. The history, the transcript and the next model call must say that, not the
whole planned reply: otherwise pi believes it already told the customer something they never
heard (and will not say it again). The OpenAI realtime API handles this the same way: on an
interruption it truncates the stored assistant item to the audio that was played.

Pure and small: given the sentence parts of the reply, how many were played in full and how much
of the next one, return the text that was heard. Words, never characters, so nothing is cut in
the middle of a word, and a short mark shows the line was cut.
"""

CUT_MARK = "…"


def heard_text(parts: list[str], done: int, fraction: float) -> str:
    """The words that were heard: `done` whole parts, plus `fraction` (0 to 1) of the next one.
    Empty when nothing was heard. A reply that played in full is returned unchanged."""
    done = max(0, min(done, len(parts)))
    if done >= len(parts):
        return " ".join(p.strip() for p in parts).strip()
    kept = [p.strip() for p in parts[:done]]
    words = parts[done].split()
    take = int(len(words) * max(0.0, min(fraction, 1.0)))
    if take:
        kept.append(" ".join(words[:take]))
    text = " ".join(kept).strip()
    return f"{text}{CUT_MARK}" if text else ""
