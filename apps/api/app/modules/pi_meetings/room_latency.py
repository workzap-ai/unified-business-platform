"""How long each step of one spoken turn took, as one log line of numbers (never any words).

A turn goes: the person stops talking -> the speech is read (STT) -> the reply is made -> the first
audio is made (TTS) -> the first piece goes out. `Marks` stamps those moments (monotonic clock)
and `line()` turns them into milliseconds, so a slow turn says which step was slow. The marks of
the current turn live in a context variable: the speech code stamps without passing anything on.
"""

import time
from collections.abc import Callable
from contextvars import ContextVar

STEPS = ("turn_end", "stt_done", "reply_ready", "tts_ready", "audio_out")


class Marks:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self.at: dict[str, float] = {}
        self.counts: dict[str, int] = {}

    def mark(self, step: str) -> None:
        """Stamp a step the first time it happens in this turn."""
        self.at.setdefault(step, self._clock())

    def count(self, name: str, value: int) -> None:
        self.counts[name] = value

    def ms(self, first: str, second: str) -> int | None:
        if first in self.at and second in self.at:
            return max(0, round((self.at[second] - self.at[first]) * 1000))
        return None


_CURRENT: ContextVar[Marks | None] = ContextVar("room_latency_marks", default=None)


def start(clock: Callable[[], float] = time.monotonic) -> Marks:
    marks = Marks(clock)
    marks.mark("turn_end")
    _CURRENT.set(marks)
    return marks


def mark(step: str) -> None:
    marks = _CURRENT.get()
    if marks is not None:
        marks.mark(step)


def count(name: str, value: int) -> None:
    marks = _CURRENT.get()
    if marks is not None:
        marks.count(name, value)


def finish() -> None:
    _CURRENT.set(None)


def line(marks: Marks, reason: str) -> str:
    """`room_latency reason=spoke stt_ms=420 reply_ms=900 tts_ms=610 first_audio_ms=2010 ...`.
    A step that did not happen in this turn is left out."""
    parts = [f"reason={reason}"]
    pairs = (
        ("stt_ms", "turn_end", "stt_done"),
        ("reply_ms", "stt_done", "reply_ready"),
        ("tts_ms", "reply_ready", "tts_ready"),
        ("first_audio_ms", "turn_end", "audio_out"),
    )
    for name, first, second in pairs:
        value = marks.ms(first, second)
        if value is not None:
            parts.append(f"{name}={value}")
    parts.extend(f"{name}={value}" for name, value in sorted(marks.counts.items()))
    return "room_latency " + " ".join(parts)
