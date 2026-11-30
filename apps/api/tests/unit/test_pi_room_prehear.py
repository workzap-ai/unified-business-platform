"""Reading a turn early (the `stream` upgrade): when a person pauses, speech-to-text starts on the
audio so far; if the turn then ends with only quiet added, that reading is the turn's reading."""

import asyncio
from array import array
from types import SimpleNamespace
from uuid import uuid4

from app.modules.pi_meetings import room_vad
from app.modules.pi_meetings.room_agent import RoomRun
from app.modules.pi_meetings.room_speech import RoomSpeech, Session, Settings
from app.modules.pi_meetings.room_vad import Turn, TurnCutter
from app.shared.scope import WorkspaceScope

RATE = 48000
FRAME = 480  # 10 ms


def voice(seconds):
    return array("h", [3000, -3000] * (FRAME // 2)).tobytes() * int(seconds * 100)


def quiet(seconds):
    return array("h", [0] * FRAME).tobytes() * int(seconds * 100)


def feed(cutter, who, pcm, t):
    """Frames of 10 ms; returns the turns that ended and the clock after them."""
    out = []
    for i in range(0, len(pcm), FRAME * 2):
        t += 0.01
        out += cutter.feed(who, pcm[i : i + FRAME * 2], t)
    return out, t


def test_the_snapshot_comes_once_after_a_pause_in_a_long_enough_turn():
    cutter = TurnCutter(RATE)
    _, t = feed(cutter, "g_1", voice(2.5), 0.0)
    assert cutter.spec_snapshot("g_1", t) is None  # no pause yet
    _, t = feed(cutter, "g_1", quiet(0.5), t)
    snap = cutter.spec_snapshot("g_1", t)
    assert snap is not None and len(snap.pcm) > 2.5 * RATE * 2
    assert cutter.spec_snapshot("g_1", t) is None  # once per turn
    assert cutter.speaking()  # the turn itself is not finished


def test_a_short_turn_or_a_short_pause_gets_no_snapshot_and_the_next_turn_can_have_one():
    cutter = TurnCutter(RATE)
    _, t = feed(cutter, "g_1", voice(1.0) + quiet(0.5), 0.0)
    assert cutter.spec_snapshot("g_1", t) is None  # under SPEC_MIN_S of voice
    turns, t = feed(cutter, "g_1", quiet(1.0), t)
    assert len(turns) == 1
    _, t = feed(cutter, "g_1", voice(2.5) + quiet(0.3), t)
    assert cutter.spec_snapshot("g_1", t) is None  # pause too short
    _, t = feed(cutter, "g_1", quiet(0.2), t)
    assert cutter.spec_snapshot("g_1", t) is not None


class Manager:
    def __init__(self, text="pi what do you think about my shop"):
        self.text = text
        self.calls = 0

    async def transcribe(self, scope, audio, mime, **kw):
        self.calls += 1
        await asyncio.sleep(0.05)
        return SimpleNamespace(text=self.text)

    async def synthesize(self, scope, text, **kw):
        return SimpleNamespace(audio=b"\x01\x00" * 2400)

    async def complete_structured(self, scope, model, **kw):
        return SimpleNamespace(value=model(reply="That sounds slow to me."))


class Out:
    async def write(self, pcm, rate):
        pass

    async def flush(self):
        pass


def make(fast=frozenset({"stream"})):
    scope = WorkspaceScope.system(uuid4(), uuid4(), frozenset(), "test")
    manager = Manager()
    ticks = iter(range(1000, 100000, 10))
    speech = RoomSpeech(
        manager=manager,
        scope=scope,
        session=Session(Settings(mode="speak", fast=fast)),
        out=Out(),
        customers=lambda: 1,
        someone_speaking=lambda: False,
        clock=lambda: float(next(ticks)),
    )
    return speech, manager


def turn_of(pcm):
    return Turn("g_1", pcm, RATE, 0.0, len(pcm) / (RATE * 2), peak=3000)


async def test_an_early_reading_is_used_when_only_a_pause_followed():
    speech, manager = make()
    early = voice(2.5) + quiet(0.5)
    speech.prehear(turn_of(early))
    final = turn_of(early + quiet(0.4))
    assert await speech.hear(final) == "pi what do you think about my shop"
    assert manager.calls == 1  # not read a second time


async def test_an_early_reading_is_dropped_when_the_person_went_on():
    speech, manager = make()
    early = voice(2.5) + quiet(0.5)
    speech.prehear(turn_of(early))
    await asyncio.sleep(0.01)  # the early reading is under way
    final = turn_of(early + voice(1.5) + quiet(0.9))
    await speech.hear(final)
    assert manager.calls == 2  # the early one was useless, the whole turn was read again


async def test_without_the_upgrade_nothing_is_read_early():
    speech, manager = make(fast=frozenset())
    speech.prehear(turn_of(voice(2.5) + quiet(0.5)))
    assert manager.calls == 0 and not speech._pre
    await speech.hear(turn_of(voice(2.5) + quiet(0.9)))
    assert manager.calls == 1


async def test_the_agent_reads_ahead_during_the_pause_and_reads_once():
    speech, manager = make()
    run = RoomRun(speech, clock=lambda: 0.0, cutter=TurnCutter(RATE))
    clock = [0.0]
    run.clock = lambda: clock[0]
    pcm = voice(3.0) + quiet(1.2)
    for i in range(0, len(pcm), FRAME * 2):
        clock[0] += 0.01
        run.on_audio("g_1", pcm[i : i + FRAME * 2], RATE)
        await asyncio.sleep(0)
    await run.drain()
    assert manager.calls == 1  # one reading for the whole turn, started during the pause
    assert room_vad.SPEC_AFTER_S < room_vad.END_SILENCE_S
