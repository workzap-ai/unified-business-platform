"""Synthetic voice-like audio for the room voice tests (no recordings, fully deterministic).

Speech is a noisy carrier whose loudness rises and falls a few times a second with pauses: that is
what the echo check and the voice gates look at. It is NOT a model of a real voice; every number
measured on it is a statement about these signals only.
"""

import math
import random
from array import array

RATE = 48000


def speechlike(seconds: float, *, seed: int, amp: float = 4000.0, rate: int = RATE) -> list[float]:
    """A loudness-modulated noise: syllables of 3-5 per second with a short gap now and then."""
    rng = random.Random(seed)
    count = int(seconds * rate)
    out: list[float] = []
    t = 0.0
    while len(out) < count:
        syllable = rng.uniform(0.14, 0.28)
        pause = rng.choice([0.0, 0.0, 0.05, 0.12, 0.3])
        n = int(syllable * rate)
        peak = amp * rng.uniform(0.5, 1.0)
        for i in range(n):
            out.append(rng.uniform(-1, 1) * peak * math.sin(math.pi * i / n) ** 1.5)
        out.extend(rng.uniform(-1, 1) * 0.0 for _ in range(int(pause * rate)))
        t += syllable + pause
    return out[:count]


def noise(seconds: float, *, seed: int, rms: float = 60.0, rate: int = RATE) -> list[float]:
    rng = random.Random(seed)
    return [rng.gauss(0, rms) for _ in range(int(seconds * rate))]


def hum(seconds: float, *, amp: float = 900.0, rate: int = RATE) -> list[float]:
    return [amp * math.sin(2 * math.pi * 120 * i / rate) for i in range(int(seconds * rate))]


def delay(signal: list[float], seconds: float, rate: int = RATE) -> list[float]:
    return [0.0] * int(seconds * rate) + signal


def scale(signal: list[float], gain: float) -> list[float]:
    return [s * gain for s in signal]


def mix(*signals: list[float]) -> list[float]:
    length = max(len(s) for s in signals)
    out = [0.0] * length
    for s in signals:
        for i, v in enumerate(s):
            out[i] += v
    return out


def pcm(signal: list[float]) -> bytes:
    return array("h", (max(-32768, min(32767, int(v))) for v in signal)).tobytes()


def frames(data: bytes, ms: int = 10, rate: int = RATE) -> list[bytes]:
    size = int(rate * ms / 1000) * 2
    return [data[i : i + size] for i in range(0, len(data), size)]


def vowelish(seconds: float, *, seed: int, rate: int = 16000, peak: float = 6000.0) -> list[float]:
    """A voiced, vowel-like sound (a pulse train through three resonances) in syllables with pauses:
    clearly not noise, with quiet gaps to measure a room's noise from. Not real speech."""
    rng = random.Random(seed)
    forms = ((700, 90), (1220, 110), (2600, 160))
    out: list[float] = []
    state = [[0.0, 0.0] for _ in forms]
    while len(out) < int(seconds * rate):
        f0 = rng.uniform(100, 180)
        period = int(rate / f0)
        syllable = int(rng.uniform(0.18, 0.35) * rate)
        for i in range(syllable):
            x = 1.0 if i % period == 0 else 0.0
            total = 0.0
            for k, (f, bw) in enumerate(forms):
                r = math.exp(-math.pi * bw / rate)
                y = x + 2 * r * math.cos(2 * math.pi * f / rate) * state[k][0] - r * r * state[k][1]
                state[k][1], state[k][0] = state[k][0], y
                total += y
            out.append(total * math.sin(math.pi * i / syllable) ** 1.2)
        out.extend([0.0] * int(rng.uniform(0.1, 0.4) * rate))
    top = max(abs(v) for v in out) or 1.0
    return [v / top * peak for v in out[: int(seconds * rate)]]


def sdr(clean: list[float], other: list[float]) -> float:
    """Signal-to-distortion ratio of `other` against `clean`, in dB (higher is closer)."""
    signal = sum(v * v for v in clean)
    error = sum((a - b) ** 2 for a, b in zip(clean, other, strict=False))
    return 10 * math.log10(max(signal, 1e-9) / max(error, 1e-9))
