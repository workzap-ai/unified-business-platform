"""Steady noise removed from a finished turn before speech-to-text (the `denoise` upgrade). The gain
is measured on synthetic vowel-like speech plus white noise or mains hum: it says nothing about how
real speech-to-text transcripts change (that is not measured, which is why it is a flag)."""

import math
import random
from array import array
from types import SimpleNamespace
from uuid import uuid4

import room_audio_synth as syn

from app.modules.pi_meetings import room_denoise
from app.modules.pi_meetings.room_speech import RoomSpeech, Session, Settings
from app.modules.pi_meetings.room_vad import Turn
from app.shared.scope import WorkspaceScope

R = 16000


def noisy(snr_db, kind="white", seconds=6, seed=3):
    clean = syn.vowelish(seconds, seed=seed, rate=R)
    rng = random.Random(7)
    if kind == "white":
        noise = [rng.gauss(0, 1) for _ in clean]
    else:
        noise = [
            sum(
                a * math.sin(2 * math.pi * f * i / R) for f, a in ((120, 1), (240, 0.5), (360, 0.3))
            )
            + 0.05 * rng.gauss(0, 1)
            for i in range(len(clean))
        ]
    power = sum(v * v for v in clean) / len(clean)
    noise_power = sum(v * v for v in noise) / len(noise)
    k = math.sqrt(power / (noise_power * 10 ** (snr_db / 10)))
    return clean, [c + k * n for c, n in zip(clean, noise, strict=True)]


def back(data):
    samples = array("h")
    samples.frombytes(data)
    return list(samples)


def test_noise_at_0_5_and_10_db_snr_is_reduced_by_at_least_4_db_of_sdr():
    for kind in ("white", "hum"):
        for snr in (0, 5, 10):
            clean, dirty = noisy(snr, kind)
            before = syn.sdr(clean, dirty)
            after = syn.sdr(clean, back(room_denoise.clean(syn.pcm(dirty), R)))
            assert after - before >= 4.0, (kind, snr, after - before)


def test_a_clean_turn_is_left_exactly_as_it_is():
    clean, _ = noisy(40)
    data = syn.pcm(clean)
    assert room_denoise.clean(data, R) == data


def test_a_short_turn_silence_or_odd_bytes_come_back_unchanged():
    short = syn.pcm(syn.vowelish(0.5, seed=1, rate=R))
    assert room_denoise.clean(short, R) == short
    silence = syn.pcm([0] * (2 * R))
    assert room_denoise.clean(silence, R) == silence
    assert room_denoise.clean(b"", R) == b""


def test_the_length_never_changes():
    _, dirty = noisy(5)
    data = syn.pcm(dirty)
    assert len(room_denoise.clean(data, R)) == len(data)


def test_a_failure_gives_the_original_audio_back(monkeypatch):
    import numpy as np

    def broken(*args, **kwargs):
        raise ValueError("boom")

    monkeypatch.setattr(np.fft, "rfft", broken)
    _, dirty = noisy(5)
    data = syn.pcm(dirty)
    assert room_denoise.clean(data, R) == data


class Manager:
    def __init__(self):
        self.audio = []

    async def transcribe(self, scope, audio, mime, **kw):
        self.audio.append(audio)
        return SimpleNamespace(text="pi what do you think about my shop")

    async def synthesize(self, scope, text, **kw):
        return SimpleNamespace(audio=b"\x01\x00" * 2400)

    async def complete_structured(self, scope, model, **kw):
        return SimpleNamespace(value=model(reply="ok"))


class Out:
    async def write(self, pcm, rate):
        pass

    async def flush(self):
        pass


def speech(fast):
    manager = Manager()
    scope = WorkspaceScope.system(uuid4(), uuid4(), frozenset(), "test")
    return RoomSpeech(
        manager=manager,
        scope=scope,
        session=Session(Settings(mode="speak", fast=fast)),
        out=Out(),
        customers=lambda: 1,
        someone_speaking=lambda: False,
        clock=lambda: 0.0,
    ), manager


async def test_the_upgrade_changes_what_is_sent_to_speech_to_text_only_when_on():
    _, dirty = noisy(5, seconds=4)
    turn = Turn("g_1", syn.pcm(dirty), R, 0.0, 4.0, peak=3000)
    off, manager_off = speech(frozenset())
    on, manager_on = speech(frozenset({"denoise"}))
    await off.hear(turn)
    await on.hear(turn)
    assert manager_off.audio[0] != manager_on.audio[0]
    assert len(manager_off.audio[0]) == len(manager_on.audio[0])
    again, manager_again = speech(frozenset())
    await again.hear(turn)
    assert manager_again.audio[0] == manager_off.audio[0]  # off is exactly as before
