"""Telling pi's own voice, picked up again by a customer's microphone, from a person talking.

A customer on speakers sends pi's voice back into the room a moment later, quieter and a little
changed. Without help that echo looks like a person: it cuts pi off (barge-in) and can even become a
"turn" that pi answers. pi knows exactly what it is saying, so it keeps the loudness pattern (the
envelope, 20 ms at a time) of its own outgoing audio as a reference and asks, of what comes in:
does this rise and fall like pi's voice a moment ago, only quieter? A person speaking over pi has
their own rhythm and does not match; a person talking louder than the echo breaks the match too.

Pure Python on 16-bit mono PCM, no sound is kept: only one loudness number per 20 ms, for a few
seconds. The caller decides what to do with a frame that is an echo (the turn cutter treats it as
quiet). This is the cheap, light cousin of acoustic echo cancellation: it does not clean the audio,
it only says "that is probably pi".
"""

import math
from array import array
from dataclasses import dataclass, field

WINDOW_S = 0.02  # one loudness number per this long
LOOK_S = 1.0  # how much of the incoming sound is compared with pi's voice (a few syllables)
MAX_LAG_S = 1.4  # how long after pi's audio was sent its echo can come back (network and speaker)
KEEP_S = 4.0  # the loudness history kept, per stream
MIN_CORR = 0.85  # how alike the rise and fall must be to call it an echo
MIN_REF_RMS = 300.0  # pi's voice must have been at least this loud (16-bit samples) at that time
GAIN_RANGE = (0.003, 2.5)  # the echo is quieter than pi's voice, or at most a little louder
MIN_VARIATION = 0.05  # a steady sound (a fan, a hum) does not rise and fall: never an echo
# a real echo keeps the same delay: it counts only when most of the last verdicts agree on it
VOTES = 8
VOTES_NEEDED = 6
LAG_SLACK = 2  # windows


def level(frame: bytes) -> float:
    samples = array("h")
    samples.frombytes(frame[: len(frame) - len(frame) % 2])
    if not samples:
        return 0.0
    return math.sqrt(sum(s * s for s in samples) / len(samples))


@dataclass
class _Stream:
    done: dict[int, float] = field(default_factory=dict)  # window index -> loudness
    sum_sq: float = 0.0
    count: int = 0
    window: int | None = None  # index of the window being filled
    lags: list[int | None] = field(default_factory=list)  # the delay found in each recent window
    judged: int | None = None  # the window the last verdict was made for
    echo: bool = False


class EchoReference:
    def __init__(self) -> None:
        self._ref: dict[int, float] = {}  # pi's own loudness by window index
        self._next_ref = 0.0  # where on the clock the next piece of pi's audio is heard
        self._inputs: dict[str, _Stream] = {}

    @staticmethod
    def _index(at: float) -> int:
        return round(at / WINDOW_S)

    def note_output(self, pcm: bytes, rate: int, at: float) -> None:
        """A piece of pi's voice (16-bit mono PCM at `rate`) was sent to the room at time `at`.
        Pieces follow each other on a timeline of their own (what is HEARD in order), not on the
        moments they were sent: pi may send a little ahead of what is being played."""
        start = max(at, self._next_ref)
        step = max(1, int(rate * WINDOW_S)) * 2  # bytes per window
        for i, offset in enumerate(range(0, len(pcm), step)):
            self._ref[self._index(start) + i] = level(pcm[offset : offset + step])
        self._next_ref = start + (len(pcm) / 2) / rate
        floor = self._index(at) - self._index(KEEP_S)
        if len(self._ref) > self._index(KEEP_S) * 3:
            self._ref = {k: v for k, v in self._ref.items() if k >= floor}

    def active(self, at: float) -> bool:
        """True while pi's voice was sent lately enough that an echo could still be arriving."""
        return at <= self._next_ref + MAX_LAG_S

    def note_input(self, who: str, frame: bytes, rate: int, at: float) -> None:
        """A frame of 16-bit mono PCM from a person, at time `at`."""
        stream = self._inputs.setdefault(who, _Stream())
        index = self._index(at)
        if stream.window is None:
            stream.window = index
        if index != stream.window:
            if stream.count:
                stream.done[stream.window] = math.sqrt(stream.sum_sq / stream.count)
            stream.window, stream.sum_sq, stream.count = index, 0.0, 0
            floor = index - self._index(KEEP_S)
            if len(stream.done) > self._index(KEEP_S) * 2:
                stream.done = {k: v for k, v in stream.done.items() if k >= floor}
        samples = array("h")
        samples.frombytes(frame[: len(frame) - len(frame) % 2])
        stream.sum_sq += sum(s * s for s in samples)
        stream.count += len(samples)

    def is_echo(self, who: str, at: float) -> bool:
        """Does what this person sent over the last moments rise and fall like pi's own voice a
        little earlier, only quieter, and at the same delay as a moment ago? Judged once per 20 ms
        window (asking again within it gives the same answer)."""
        stream = self._inputs.get(who)
        if stream is None:
            return False
        index = self._index(at)
        if stream.judged == index:
            return stream.echo
        stream.judged = index
        lag = self._best_lag(stream, at) if self._ref and self.active(at) else None
        stream.lags = [*stream.lags, lag][-VOTES:]
        found = sorted(v for v in stream.lags if v is not None)
        stream.echo = False
        if len(stream.lags) == VOTES and len(found) >= VOTES_NEEDED:
            middle = found[len(found) // 2]
            agree = sum(1 for v in found if abs(v - middle) <= LAG_SLACK)
            stream.echo = agree >= VOTES_NEEDED
        return stream.echo

    def _best_lag(self, stream: _Stream, at: float) -> int | None:
        """The delay, in windows, at which the last LOOK_S of this stream best matches pi's own
        voice (quieter than it, or a little louder), or None when nothing matches."""
        last = self._index(at) - 1  # the last window that is complete
        n = round(LOOK_S / WINDOW_S)
        x = [stream.done.get(last - n + 1 + k, 0.0) for k in range(n)]
        if _spread(x) < MIN_VARIATION:
            return None  # steady (or silent): not a voice rising and falling
        best, best_lag = 0.0, None
        for lag in range(0, round(MAX_LAG_S / WINDOW_S) + 1):
            y = [self._ref.get(last - n + 1 + k - lag, 0.0) for k in range(n)]
            if sum(y) / n < MIN_REF_RMS:
                continue
            corr = _pearson(x, y)
            if corr < MIN_CORR or corr <= best:
                continue
            gain = sum(a * b for a, b in zip(x, y, strict=True)) / max(1e-9, sum(b * b for b in y))
            if GAIN_RANGE[0] <= gain <= GAIN_RANGE[1]:
                best, best_lag = corr, lag
        return best_lag

    def forget(self, who: str) -> None:
        self._inputs.pop(who, None)


def _spread(values: list[float]) -> float:
    """Variation of a loudness series relative to its mean (0 for a steady sound)."""
    mean = sum(values) / len(values)
    if mean <= 0:
        return 0.0
    return math.sqrt(sum((v - mean) ** 2 for v in values) / len(values)) / mean


def _pearson(a: list[float], b: list[float]) -> float:
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    cov = sum((p - ma) * (q - mb) for p, q in zip(a, b, strict=True))
    va = sum((p - ma) ** 2 for p in a)
    vb = sum((q - mb) ** 2 for q in b)
    if va <= 1e-9 or vb <= 1e-9:
        return 0.0
    return cov / math.sqrt(va * vb)
