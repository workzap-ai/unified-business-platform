"""The neural voice detector (the `nvad` upgrade): the gate logic with a scripted model, and, where
onnxruntime is installed, the real Silero model on synthetic signals (not speech: the real model is
only shown to reject beeps, hum and noise, the sounds that made speech-to-text invent sentences)."""

import asyncio
import math
import random
from array import array
from types import SimpleNamespace
from uuid import uuid4

import pytest
import room_audio_synth as syn

from app.modules.pi_meetings import room_nvad
from app.modules.pi_meetings.room_agent import RoomRun
from app.modules.pi_meetings.room_speech import RoomSpeech, Session, Settings
from app.modules.pi_meetings.room_vad import TurnCutter
from app.shared.scope import WorkspaceScope

np = pytest.importorskip("numpy")


class Scripted:
    """A stand-in for the ONNX session: returns the next scripted probability for each chunk."""

    def __init__(self, probabilities):
        self.probabilities = list(probabilities)
        self.inputs = []

    def run(self, outputs, feed):
        self.inputs.append(feed["input"].shape)
        p = self.probabilities.pop(0) if self.probabilities else 0.0
        return [np.array([[p]], dtype="float32"), feed["state"]]


def chunk_bytes(n=1):
    return array("h", [1000] * (room_nvad.CHUNK * n)).tobytes()


def test_each_32_ms_chunk_is_judged_with_the_context_in_front(monkeypatch):
    fake = Scripted([0.9, 0.1])
    monkeypatch.setattr(room_nvad, "_session", fake)
    probe = room_nvad.VoiceProbe()
    assert probe.push(chunk_bytes(1)[:100]) is None  # not 32 ms yet
    assert probe.push(chunk_bytes(1)) is True
    assert fake.inputs == [(1, room_nvad.CONTEXT + room_nvad.CHUNK)]
    probe.push(chunk_bytes(1))
    assert len(fake.inputs) == 2


def test_voice_has_hysteresis_so_it_does_not_flicker(monkeypatch):
    monkeypatch.setattr(room_nvad, "_session", Scripted([0.6, 0.45, 0.30, 0.45, 0.6]))
    probe = room_nvad.VoiceProbe()
    verdicts = [probe.push(chunk_bytes(1)) for _ in range(5)]
    # starts at 0.5, holds above 0.35, ends below it, and needs 0.5 again to restart
    assert verdicts == [True, True, False, False, True]


def test_two_chunks_in_one_push_are_both_judged(monkeypatch):
    fake = Scripted([0.9, 0.9])
    monkeypatch.setattr(room_nvad, "_session", fake)
    room_nvad.VoiceProbe().push(chunk_bytes(2))
    assert len(fake.inputs) == 2


def test_an_unusable_detector_says_so_once_and_changes_nothing(monkeypatch, caplog):
    monkeypatch.setattr(room_nvad, "_session", None)
    monkeypatch.setattr(room_nvad, "_unavailable", False)
    monkeypatch.setattr(room_nvad, "MODEL_PATH", room_nvad.MODEL_PATH.with_name("missing.onnx"))
    with caplog.at_level("WARNING", logger="app.modules.pi_meetings.room_nvad"):
        assert room_nvad.available() is False
        assert room_nvad.available() is False
    assert sum("room_nvad_unavailable" in r.getMessage() for r in caplog.records) == 1


def test_a_loud_frame_the_detector_rejects_counts_as_quiet():
    loud = syn.pcm([4000, -4000] * 240)  # 10 ms
    cutter = TurnCutter(syn.RATE)
    t = 0.0
    for _ in range(100):  # a second of loud non-voice
        t += 0.01
        assert cutter.feed("g_1", loud, t, voiced=False) == []
    assert not cutter.speaking()
    for _ in range(100):  # the same sound judged as voice, or with no verdict at all
        t += 0.01
        cutter.feed("g_1", loud, t, voiced=True)
    assert cutter.speaking()
    other = TurnCutter(syn.RATE)
    for n in range(100):
        other.feed("g_1", loud, n * 0.01, voiced=None)
    assert other.speaking()  # no verdict: the loudness gate works alone, as before


class Manager:
    async def transcribe(self, scope, audio, mime, **kw):
        return SimpleNamespace(text="x")

    async def synthesize(self, scope, text, **kw):
        return SimpleNamespace(audio=b"\x01\x00" * 2400)

    async def complete_structured(self, scope, model, **kw):
        return SimpleNamespace(value=model(reply="ok"))


class Out:
    async def write(self, pcm, rate):
        pass

    async def flush(self):
        pass


def agent(fast):
    scope = WorkspaceScope.system(uuid4(), uuid4(), frozenset(), "test")
    clock = [0.0]
    speech = RoomSpeech(
        manager=Manager(),
        scope=scope,
        session=Session(Settings(mode="speak", fast=fast)),
        out=Out(),
        customers=lambda: 1,
        someone_speaking=lambda: False,
        clock=lambda: clock[0],
    )
    return RoomRun(speech, clock=lambda: clock[0], cutter=TurnCutter(syn.RATE)), clock


class FakeProbe:
    verdict = False

    def push(self, pcm):
        return FakeProbe.verdict


async def beeps(run, clock, seconds=1.5):
    loud = syn.pcm([4000, -4000] * 240)
    for n in range(int(seconds * 100)):
        clock[0] = n * 0.01
        run.on_audio("g_1", loud, syn.RATE)
        await asyncio.sleep(0)


async def test_with_the_upgrade_a_beep_the_detector_rejects_never_starts_a_turn(monkeypatch):
    monkeypatch.setattr(room_nvad, "available", lambda: True)
    monkeypatch.setattr(room_nvad, "VoiceProbe", FakeProbe)
    FakeProbe.verdict = False
    run, clock = agent(frozenset({"nvad"}))
    await beeps(run, clock)
    assert not run.cutter.speaking()
    FakeProbe.verdict = True  # the same sound, judged to be a voice
    run2, clock2 = agent(frozenset({"nvad"}))
    await beeps(run2, clock2)
    assert run2.cutter.speaking()


async def test_without_the_upgrade_or_without_the_model_the_loudness_gate_decides(monkeypatch):
    monkeypatch.setattr(room_nvad, "available", lambda: True)
    monkeypatch.setattr(room_nvad, "VoiceProbe", FakeProbe)
    FakeProbe.verdict = False
    run, clock = agent(frozenset())  # upgrade off
    await beeps(run, clock)
    assert run.cutter.speaking()
    monkeypatch.setattr(room_nvad, "available", lambda: False)  # on, but no model
    run2, clock2 = agent(frozenset({"nvad"}))
    await beeps(run2, clock2)
    assert run2.cutter.speaking()


# -- the real model (needs onnxruntime; skipped where it is not installed) -----------------------


def probabilities(signal):
    pytest.importorskip("onnxruntime")
    assert room_nvad.available()
    probe = room_nvad.VoiceProbe()
    data = array("h", (max(-32768, min(32767, int(v))) for v in signal)).tobytes()
    out = []
    for i in range(0, len(data), 640):
        probe.push(data[i : i + 640])
        if probe.probability is not None:
            out.append(probe.probability)
    return out


def test_the_real_model_rejects_silence_noise_hum_and_a_beep():
    n = 3 * room_nvad.RATE
    rng = random.Random(1)
    signals = {
        "silence": [0] * n,
        "noise": [rng.gauss(0, 3000) for _ in range(n)],
        "hum": [3000 * math.sin(2 * math.pi * 120 * i / room_nvad.RATE) for i in range(n)],
        "beep": [3000 * math.sin(2 * math.pi * 440 * i / room_nvad.RATE) for i in range(n)],
    }
    for name, signal in signals.items():
        assert max(probabilities(signal)) < room_nvad.ON, name
