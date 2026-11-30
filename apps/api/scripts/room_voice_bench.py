"""Offline benchmark of the room voice upgrades, on fake models and synthetic audio.

Run from apps/api:  python scripts/room_voice_bench.py

It runs the REAL pipeline code (turn cutter, early reading, sentence-by-sentence speech, echo
reference) with fake speech-to-text, reply and text-to-speech calls that only wait. So:
  * the latency table shows what the CODE saves given those fixed delays (the delays are guesses,
    printed at the top: change them to your own measurements from the `room_latency` log line);
  * the barge-in table shows how often synthetic echo, "hmm" and a real interruption stop pi.
Nothing here says how any of it sounds, or how real speech behaves.
"""

import asyncio
import logging
import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests" / "unit"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import room_audio_synth as syn  # noqa: E402

from app.modules.pi_meetings import room_speech, voice  # noqa: E402
from app.modules.pi_meetings.room_agent import RoomRun  # noqa: E402
from app.modules.pi_meetings.room_speech import RoomSpeech, Session, Settings  # noqa: E402
from app.modules.pi_meetings.room_vad import TurnCutter  # noqa: E402
from app.shared.scope import WorkspaceScope  # noqa: E402

STT_S, LLM_S, TTS_S = 0.9, 1.1, 0.7  # fixed waits of the fake calls (seconds): guesses
REPLY = "That sounds slow to me, and I understand why. What happens at night when nobody is there?"
FRAME = 480


class Manager:
    def __init__(self):
        self.audio_made: list[float] = []

    async def transcribe(self, scope, audio, mime, **kw):
        await asyncio.sleep(STT_S)
        return SimpleNamespace(text="pi what do you think about my shop")

    async def synthesize(self, scope, text, **kw):
        await asyncio.sleep(TTS_S)
        return SimpleNamespace(audio=b"\x01\x00" * 24000)

    async def complete_structured(self, scope, model, **kw):
        await asyncio.sleep(LLM_S)
        return SimpleNamespace(value=model(reply=REPLY))


class Out:
    def __init__(self):
        self.first: float | None = None
        self.flushes = 0

    async def write(self, pcm, rate):
        if self.first is None:
            self.first = time.monotonic()

    async def flush(self):
        self.flushes += 1


def build(fast, clock=time.monotonic):
    scope = WorkspaceScope.system(uuid4(), uuid4(), frozenset(), "bench")
    out = Out()
    speech = RoomSpeech(
        manager=Manager(),
        scope=scope,
        session=Session(Settings(mode="speak", fast=frozenset(fast))),
        out=out,
        customers=lambda: 1,
        someone_speaking=lambda: False,
        clock=clock,
    )
    # past the opening: this measures an ordinary answer, in a call that has begun
    speech.session.history.append(voice.Said(True, voice.opening()))
    speech.session.disclosed = True
    speech.session.spoken = 1
    speech.session.last_spoke_at = None
    return speech, out, RoomRun(speech, clock=clock, cutter=TurnCutter(syn.RATE))


class Capture(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines: list[str] = []

    def emit(self, record):
        message = record.getMessage()
        if message.startswith("room_latency"):
            self.lines.append(message)


async def latency(fast) -> tuple[float, str]:
    """Seconds from the person's last word to the first audio of pi's ANSWER (a filler sound such
    as "mm-hm" does not count), and the room_latency line of that turn."""
    room_speech._SPEECH_CACHE.clear()  # a kept filler line would make the second run unfairly fast
    capture = Capture()
    logger = logging.getLogger("app.modules.pi_meetings.room_speech")
    logger.addHandler(capture)
    logger.setLevel(logging.INFO)
    try:
        speech, out, run = build(fast)
        voice_pcm = syn.pcm(syn.speechlike(3.0, seed=5, amp=4000))
        quiet = syn.pcm([0] * (syn.RATE * 8))
        last_voiced = 0.0
        turn_started = 0.0
        original = speech.on_turn

        async def timed(turn):
            nonlocal turn_started
            turn_started = time.monotonic()
            return await original(turn)

        speech.on_turn = timed  # type: ignore[method-assign]
        for n, frame in enumerate(syn.frames(voice_pcm + quiet)):
            run.on_audio("g_1", frame, syn.RATE)
            run.tick()
            if n * 0.01 < 3.0 and max(frame) > 0:
                last_voiced = time.monotonic()
            await asyncio.sleep(0.01)
            if capture.lines:
                break
        await run.drain()
    finally:
        logger.removeHandler(capture)
    line = capture.lines[0] if capture.lines else ""
    match = re.search(r"first_audio_ms=(\d+)", line)
    assert match, f"pi never spoke an answer: {line!r}"
    return (turn_started - last_voiced) + int(match.group(1)) / 1000, line


def barge(fast, name) -> bool:
    """Does this sound, played while pi speaks, stop pi?"""
    fake = [100.0]
    real = room_speech.time.monotonic
    room_speech.time.monotonic = lambda: fake[0]
    try:
        speech, out, run = build(fast, clock=lambda: fake[0])
        speech.speaking = True
        speech._began = fake[0] - 2.0  # past the first moment of the line
        pi = syn.speechlike(4.0, seed=21, amp=8000)
        piece = int(syn.RATE * 0.2) * 2
        pi_pcm = syn.pcm(pi)
        if name == "echo -10 dB":
            heard = syn.scale(syn.delay(pi, 0.2), 0.316)
        elif name == "echo -20 dB":
            heard = syn.scale(syn.delay(pi, 0.4), 0.1)
        elif name == "hmm 0.3 s":
            heard = syn.delay(syn.speechlike(0.3, seed=9, amp=4000), 1.0)
        elif name == "interruption 1.5 s":
            heard = syn.delay(syn.speechlike(1.5, seed=9, amp=4000), 1.0)
        else:
            raise ValueError(name)
        heard_pcm = syn.pcm(heard)
        sent = 0
        for n, frame in enumerate(syn.frames(heard_pcm)):
            fake[0] = 100.0 + n * 0.01
            while sent < len(pi_pcm) and sent / (syn.RATE * 2) <= n * 0.01:
                speech.on_output(pi_pcm[sent : sent + piece], syn.RATE)
                sent += piece
            run.on_audio("g_1", frame, syn.RATE)
            if speech.barge_ready(run.cutter.talking_s()):
                return True
        return False
    finally:
        room_speech.time.monotonic = real


async def main() -> None:
    print(f"fake delays: STT {STT_S}s, reply {LLM_S}s, TTS {TTS_S}s per call (guesses)\n")
    print("time from the last word to pi's first audio (real code, fake waits):")
    base, base_line = await latency(())
    print(f"  upgrades off        {base:5.2f} s   {base_line}")
    new, new_line = await latency(("stream",))
    gain = f"({base - new:+.2f} s, {100 * (base - new) / base:.0f}%)"
    print(f"  stream on           {new:5.2f} s   {gain}   {new_line}")
    print("\nbarge-in: does the sound stop pi? (synthetic audio, one trial each)")
    print(f"  {'sound':20s} {'off':>6s} {'echo on':>9s}   wanted")
    for name, wanted in (
        ("echo -10 dB", "no"),
        ("echo -20 dB", "no"),
        ("hmm 0.3 s", "no"),
        ("interruption 1.5 s", "yes"),
    ):
        off = "STOPS" if barge((), name) else "keeps"
        on = "STOPS" if barge(("echo",), name) else "keeps"
        print(f"  {name:20s} {off:>6s} {on:>9s}   {wanted}")


if __name__ == "__main__":
    asyncio.run(main())
