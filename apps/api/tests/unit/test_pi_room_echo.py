"""pi's own voice coming back through a customer's microphone is not a person (the `echo` upgrade).
Everything here runs on synthetic voice-like signals (room_audio_synth.py), so the rates are
statements about those signals, not about real rooms."""

import asyncio
from types import SimpleNamespace
from uuid import uuid4

import room_audio_synth as syn

from app.modules.pi_meetings.room_agent import RoomRun
from app.modules.pi_meetings.room_echo import WINDOW_S, EchoReference
from app.modules.pi_meetings.room_speech import RoomSpeech, Session, Settings
from app.modules.pi_meetings.room_vad import TurnCutter
from app.shared.scope import WorkspaceScope

START = 10.0
SPEAK_S = 4.0


def pi_voice(seed=1):
    return syn.speechlike(SPEAK_S, seed=seed, amp=4000)


def run_echo(incoming, *, seed=1):
    """Pi speaks for SPEAK_S; `incoming` is what one microphone sends meanwhile. Returns the share
    of 20 ms windows judged an echo once 1.2 s of it has come in."""
    ref = EchoReference()
    voice = syn.pcm(pi_voice(seed))
    piece = int(syn.RATE * 0.2) * 2
    for i in range(0, len(voice), piece):  # pi sends its voice in 0.2 s pieces, as it plays it
        ref.note_output(voice[i : i + piece], syn.RATE, START + i / (syn.RATE * 2))
    flags = []
    for n, frame in enumerate(syn.frames(syn.pcm(incoming))):
        at = START + (n + 1) * 0.01
        ref.note_input("g_1", frame, syn.RATE, at)
        if n % 2 == 1 and at - START >= 1.2:
            flags.append(ref.is_echo("g_1", at))
    return sum(flags) / max(1, len(flags))


def test_pi_s_voice_coming_back_quieter_is_an_echo_at_minus_10_and_minus_20_db():
    for gain in (0.316, 0.1):
        echo = syn.mix(syn.scale(syn.delay(pi_voice(), 0.25), gain), syn.noise(SPEAK_S, seed=9))
        assert run_echo(echo) >= 0.9, gain


def test_the_echo_delay_can_be_anything_up_to_the_search_window():
    for seconds in (0.05, 0.4, 0.9):
        echo = syn.mix(syn.scale(syn.delay(pi_voice(), seconds), 0.2), syn.noise(SPEAK_S, seed=9))
        assert run_echo(echo) >= 0.85, seconds


def test_a_person_with_their_own_rhythm_is_not_an_echo():
    person = syn.mix(syn.speechlike(SPEAK_S, seed=77, amp=4000), syn.noise(SPEAK_S, seed=3))
    assert run_echo(person) <= 0.08


def test_a_person_talking_louder_over_pi_breaks_the_match():
    echo = syn.scale(syn.delay(pi_voice(), 0.25), 0.1)
    person = syn.speechlike(SPEAK_S, seed=77, amp=4000)
    assert run_echo(syn.mix(echo, person)) <= 0.15


def test_a_steady_hum_and_silence_are_not_an_echo():
    assert run_echo(syn.hum(SPEAK_S)) == 0.0
    assert run_echo(syn.noise(SPEAK_S, seed=2)) <= 0.05


def test_a_short_hmm_over_pi_is_not_an_echo():
    hmm = syn.mix(syn.delay(syn.speechlike(0.3, seed=5, amp=3500), 1.0), syn.noise(SPEAK_S, seed=2))
    assert run_echo(hmm) <= 0.08


def test_before_pi_speaks_and_long_after_nothing_is_an_echo():
    ref = EchoReference()
    for n, frame in enumerate(syn.frames(syn.pcm(syn.speechlike(1.0, seed=4)))):
        ref.note_input("g_1", frame, syn.RATE, 5.0 + n * 0.01)
        assert not ref.is_echo("g_1", 5.0 + n * 0.01)
    voice = syn.pcm(pi_voice())
    ref.note_output(voice, syn.RATE, 20.0)
    assert not ref.active(20.0 + SPEAK_S + 3.0)  # long after pi stopped: no echo is arriving


def test_the_window_is_twenty_milliseconds():
    assert WINDOW_S == 0.02


class Manager:
    async def transcribe(self, scope, audio, mime, **kw):
        return SimpleNamespace(text="x")

    async def synthesize(self, scope, text, **kw):
        return SimpleNamespace(audio=b"\x01\x00" * 24000)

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
    run = RoomRun(speech, clock=lambda: clock[0], cutter=TurnCutter(syn.RATE))
    return speech, run, clock


async def feed_echo_while_pi_speaks(fast):
    """Pi's voice goes out; the same voice comes back at -10 dB 0.2 s later for 4 s. Returns how
    long the turn cutter thought a person was talking (the barge-in clock) at its worst."""
    speech, run, clock = agent(fast)
    voice = syn.pcm(syn.speechlike(SPEAK_S, seed=21, amp=8000))
    echo = syn.pcm(syn.scale(syn.delay(syn.speechlike(SPEAK_S, seed=21, amp=8000), 0.2), 0.316))
    piece = int(syn.RATE * 0.2) * 2
    speech.speaking = True
    worst = 0.0
    sent = 0
    for n, frame in enumerate(syn.frames(echo)):
        clock[0] = START + n * 0.01
        while sent < len(voice) and sent / (syn.RATE * 2) <= n * 0.01:  # pi sends as it plays
            run.speech.on_output(voice[sent : sent + piece], syn.RATE * 1)
            sent += piece
        run.on_audio("g_1", frame, syn.RATE)
        worst = max(worst, run.cutter.talking_s())
        await asyncio.sleep(0)
    return worst


async def test_with_the_upgrade_the_echo_never_starts_a_turn_or_a_barge_in():
    speech, run, clock = agent(frozenset({"echo"}))
    assert speech.on_output is not None
    worst = await feed_echo_while_pi_speaks(frozenset({"echo"}))
    assert worst < 0.6  # never long enough to stop pi (barge-in needs 0.6 s)


async def test_without_the_upgrade_the_same_echo_looks_like_a_person():
    worst = await feed_echo_while_pi_speaks(frozenset())
    assert worst >= 0.6
