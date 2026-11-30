"""The per-turn timing line and the plumbing of the voice upgrade flags (all default off)."""

import logging
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.modules.pi import policy
from app.modules.pi_meetings import room_agent_claim, room_latency
from app.modules.pi_meetings.room_agent import RoomRun
from app.modules.pi_meetings.room_agent_claim import VOICE_FLAGS, Orders
from app.modules.pi_meetings.room_speech import RoomSpeech, Session, Settings
from app.modules.pi_meetings.room_vad import Turn
from app.shared.errors import BusinessRuleViolation
from app.shared.scope import WorkspaceScope


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def test_the_line_has_milliseconds_and_counts_and_no_words():
    clock = Clock()
    marks = room_latency.Marks(clock)
    marks.mark("turn_end")
    clock.now += 0.42
    marks.mark("stt_done")
    clock.now += 0.9
    marks.mark("reply_ready")
    clock.now += 0.61
    marks.mark("tts_ready")
    clock.now += 0.05
    marks.mark("audio_out")
    marks.count("sentences", 2)
    line = room_latency.line(marks, "spoke")
    assert line == (
        "room_latency reason=spoke stt_ms=420 reply_ms=900 tts_ms=610 first_audio_ms=1980 "
        "sentences=2"
    )


def test_a_step_that_did_not_happen_is_left_out_and_a_mark_keeps_its_first_time():
    clock = Clock()
    marks = room_latency.Marks(clock)
    marks.mark("turn_end")
    clock.now += 1
    marks.mark("stt_done")
    clock.now += 5
    marks.mark("stt_done")  # a second stamp does not move the first
    line = room_latency.line(marks, "unheard")
    assert line == "room_latency reason=unheard stt_ms=1000"


class Manager:
    def __init__(self):
        self.tts = []

    async def transcribe(self, scope, audio, mime, **kw):
        return SimpleNamespace(text="pi what do you think about my shop")

    async def synthesize(self, scope, text, **kw):
        self.tts.append(text)
        return SimpleNamespace(audio=b"\x01\x00" * 24000)

    async def complete_structured(self, scope, model, **kw):
        return SimpleNamespace(value=model(reply="That sounds slow to me."))


class Out:
    async def write(self, pcm, rate):
        pass

    async def flush(self):
        pass


def make_speech():
    scope = WorkspaceScope.system(uuid4(), uuid4(), frozenset(), "test")
    ticks = iter(range(1000, 100000, 10))
    return RoomSpeech(
        manager=Manager(),
        scope=scope,
        session=Session(Settings(mode="speak")),
        out=Out(),
        customers=lambda: 1,
        someone_speaking=lambda: False,
        clock=lambda: float(next(ticks)),
    )


async def test_a_spoken_turn_logs_one_timing_line_without_any_words(caplog):
    speech = make_speech()
    turn = Turn("g_1", b"\x10\x00" * 16000, 16000, 0.0, 1.0, peak=3000)
    with caplog.at_level(logging.INFO, logger="app.modules.pi_meetings.room_speech"):
        assert await speech.on_turn(turn) == "disclosed"
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("room_latency")]
    assert len(lines) == 1
    assert "reason=disclosed" in lines[0] and "first_audio_ms=" in lines[0]
    assert "shop" not in lines[0] and "pi" not in lines[0].replace("room_latency", "")


def test_every_voice_flag_is_a_validated_boolean_and_off_by_default():
    base = {
        "language": "auto",
        "service_mode": "auto",
        "pi_mode": "brain",
        "tone": "friendly",
        "greeting": "",
        "sign_off": "",
    }
    for flag in VOICE_FLAGS:
        policy.validate_section("response_rules", {**base, "brain": {flag: True}})
        with pytest.raises(BusinessRuleViolation):
            policy.validate_section("response_rules", {**base, "brain": {flag: "yes"}})
    assert Orders.__dataclass_fields__["voice"].default == frozenset()


def test_the_orders_carry_the_flags_into_the_session_settings():
    speech = make_speech()
    run = RoomRun(speech, clock=Clock())
    orders = Orders(
        room_id=uuid4(),
        meeting_id=uuid4(),
        started_at=None,
        call_id="c",
        scope=speech.scope,
        speak=True,
        muted=False,
        intake=False,
        language="",
        stay=True,
        voice=frozenset({"stream", "echo"}),
    )
    run.apply(orders)
    assert speech.session.settings.fast == frozenset({"stream", "echo"})
    run.apply(Orders(**{**orders.__dict__, "voice": frozenset()}))
    assert speech.session.settings.fast == frozenset()
    assert room_agent_claim.VOICE_FLAGS["meeting_room_stream"] == "stream"
