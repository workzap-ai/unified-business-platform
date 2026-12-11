"""One spoken turn in a room: heard, decided, spoken, cut off."""

from types import SimpleNamespace
from uuid import uuid4

from app.ai.errors import GatewayUnavailable
from app.modules.pi_meetings import room_speech, voice
from app.modules.pi_meetings.room_speech import RoomSpeech, Session, Settings
from app.modules.pi_meetings.room_vad import Turn
from app.shared.scope import WorkspaceScope

RATE = 48000
PCM = b"\x10\x00" * RATE  # one second


def turn(who="g_1"):
    return Turn(who, PCM, RATE, 0.0, 1.0)


class Manager:
    def __init__(self, heard="pi what do you think about my shop", reply="That sounds slow to me."):
        self.heard, self.reply = heard, reply
        self.stt_calls, self.tts = [], []
        self.fail_stt = self.fail_tts = False

    async def transcribe(self, scope, audio, mime, **kw):
        self.stt_calls.append((mime, kw))
        if self.fail_stt:
            raise GatewayUnavailable("down")
        return SimpleNamespace(text=self.heard)

    async def synthesize(self, scope, text, **kw):
        self.tts.append((text, kw))
        if self.fail_tts:
            raise GatewayUnavailable("down")
        return SimpleNamespace(audio=b"\x01\x00" * 24000)  # one second at 24 kHz

    async def complete_structured(self, scope, model, **kw):
        return SimpleNamespace(value=model(reply=self.reply))


class Out:
    def __init__(self):
        self.written, self.flushes = [], 0

    async def write(self, pcm, rate):
        self.written.append((len(pcm), rate))

    async def flush(self):
        self.flushes += 1


def build(manager=None, *, mode="speak", customers=1, busy=False, intake=False, **kw):
    manager = manager or Manager()
    out = Out()
    scope = WorkspaceScope.system(uuid4(), uuid4(), frozenset(), "test")
    session = Session(Settings(mode=mode, intake=intake))
    clock = iter(range(1000, 100000, 10))
    speech = RoomSpeech(
        manager=manager,
        scope=scope,
        session=session,
        out=out,
        customers=lambda: customers,
        someone_speaking=lambda: busy,
        clock=lambda: float(next(clock)),
        **kw,
    )
    return speech, manager, out, session


async def test_the_first_thing_pi_says_is_the_ai_disclosure():
    speech, manager, out, session = build()
    assert await speech.on_turn(turn()) == "disclosed"
    assert manager.tts[0][0] == voice.opening()
    assert "AI" in manager.tts[0][0]
    assert session.disclosed and session.spoken == 1 and out.written


async def test_after_that_pi_answers_through_the_voice_gate():
    speech, manager, out, session = build()
    await speech.on_turn(turn())
    assert await speech.on_turn(turn()) == "spoke"
    assert manager.tts[-1][0] == "That sounds slow to me."
    assert session.spoken == 2


async def test_a_reply_that_breaks_a_rule_becomes_the_safe_line():
    speech, manager, _, _ = build(Manager(reply="It costs 5000 rupees, so pay now?"))
    await speech.on_turn(turn())
    speech.session.last_spoke_at = 0.0  # long ago: the safe line is not held back
    await speech.on_turn(turn())
    spoken = manager.tts[1][0]
    assert "5000" not in spoken and "pay" not in spoken.lower()


async def test_not_named_means_silence_and_no_speech_call():
    speech, manager, out, _ = build(Manager(heard="so about the invoice we sent"))
    assert await speech.on_turn(turn("s_1")) == "not_addressed"
    assert manager.tts == [] and out.written == []


async def test_off_and_muted_stay_silent():
    speech, manager, _, _ = build(mode="off")
    assert await speech.on_turn(turn()) == "mode"
    speech, manager, _, session = build()
    session.muted = True
    assert await speech.on_turn(turn()) == "muted"
    assert manager.tts == []


async def test_a_mute_set_by_the_server_stops_the_audio_before_it_starts():
    async def muted():
        return True

    speech, manager, out, _ = build(is_muted=muted)
    assert await speech.on_turn(turn()) == "muted"
    assert manager.tts == [] and out.written == []


async def test_nobody_is_talked_over():
    speech, manager, _, _ = build(busy=True)
    assert await speech.on_turn(turn()) == "someone_speaking"
    assert manager.tts == []


async def test_a_lone_customer_is_answered_in_intake_without_the_name():
    speech, manager, _, _ = build(Manager(heard="we sell clothes in a small shop"), intake=True)
    assert await speech.on_turn(turn("g_1")) == "disclosed"


async def test_barge_in_cuts_pi_off_at_the_next_piece():
    speech, manager, out, session = build()

    class CutOut(Out):
        async def write(self, pcm, rate):
            await super().write(pcm, rate)
            speech.barge_in()

    speech.out = cut = CutOut()
    await speech.on_turn(turn())
    assert len(cut.written) == 1 and cut.flushes == 1
    assert not speech.speaking


async def test_a_person_cannot_cut_pi_off_in_its_first_moment_or_during_the_disclosure():
    """Found live: pi started, a customer mic (or a turn already running) cut it off at once, so
    the AI disclosure never reached anyone and it was made again, again cut."""
    import time

    from app.modules.pi_meetings import room_speech

    speech, _, _, _ = build()
    assert not speech.barge_ready(5.0)  # pi is not speaking
    speech.speaking = True
    speech._began = time.monotonic()
    assert not speech.barge_ready(5.0)  # its first moment is not interruptible
    speech._began = time.monotonic() - room_speech.BARGE_GRACE_S - 0.1
    assert speech.barge_ready(5.0) and not speech.barge_ready(0.1)
    speech._protected = True  # the AI disclosure is said whole
    assert not speech.barge_ready(5.0)
    speech.barge_in()  # a mute still stops it at once
    assert speech._cut.is_set()


def test_a_transcript_in_a_script_nobody_uses_is_a_wrong_guess():
    from app.modules.pi_meetings.room_speech import wrong_script

    assert wrong_script("नहीं जबाब देने मे ं लेट हो याथा")  # Hindi letters (seen live)
    assert wrong_script("Большое.")  # Russian letters (seen live)
    assert not wrong_script("میں نے اپنی شاپ سے ویڈیو ڈالی ہے")  # Urdu
    assert not wrong_script("pi, meri dukan Lahore mein hai")  # Roman Urdu
    assert not wrong_script("Media orders, what else?")
    assert not wrong_script("1234 !!")  # no letters at all


async def test_urdu_read_as_hindi_is_read_again_as_urdu():
    class Guessing(Manager):
        async def transcribe(self, scope, audio, mime, **kw):
            self.stt_calls.append((mime, kw))
            text = (
                "नहीं जबाब देने में लेट हो गया" if kw["language"] is None else "جواب دینے میں لیٹ ہو گیا"
            )
            return SimpleNamespace(text=text)

    manager = Guessing()
    speech, _, _, _ = build(manager)
    heard = await speech.hear(turn())
    assert heard == "جواب دینے میں لیٹ ہو گیا"
    assert [kw["language"] for _, kw in manager.stt_calls] == [None, "ur"]


async def test_a_wrong_script_that_stays_wrong_is_unheard():
    manager = Manager(heard="Большое.")
    speech, _, _, _ = build(manager)
    assert await speech.hear(turn()) == ""


async def test_speech_to_text_down_is_silence_not_a_crash():
    manager = Manager()
    manager.fail_stt = True
    speech, _, out, _ = build(manager)
    assert await speech.on_turn(turn()) == "unheard"
    assert out.written == []


async def test_text_to_speech_down_means_nothing_is_said_and_nothing_is_counted():
    manager = Manager()
    manager.fail_tts = True
    speech, _, out, session = build(manager)
    assert await speech.on_turn(turn()) == "not_spoken"
    assert session.spoken == 0 and not session.disclosed and out.written == []


async def test_a_spoken_phone_number_never_reaches_the_transcript_or_the_model():
    lines = []

    async def on_line(who, text):
        lines.append((who, text))

    speech, _, _, _ = build(Manager(heard="pi call me on 0 3 0 0 1 2 3 4 5 6 7"), on_line=on_line)
    await speech.on_turn(turn())
    assert "1 2 3 4" not in lines[0][1]
    assert lines[0][1].startswith("pi call me")


async def test_both_sides_of_the_conversation_are_given_to_the_transcript():
    lines = []

    async def on_line(who, text):
        lines.append(who)

    speech, _, _, _ = build(on_line=on_line)
    await speech.on_turn(turn("g_1"))
    assert lines == ["g_1", voice.PI_LABEL]


def test_resampling_keeps_length_ratio_and_wav_is_valid():
    down = room_speech.resample(PCM, 48000, 16000)
    assert len(down) * 3 == len(PCM)
    up = room_speech.resample(down, 16000, 48000)
    assert len(up) == len(PCM)
    assert room_speech.wav(down, 16000)[:4] == b"RIFF"


async def test_the_speech_to_text_gets_the_spelling_hint_and_an_echo_of_it_is_dropped():
    from app.modules.pi_meetings import room_speech

    asked = {}
    manager = Manager(heard="Workzap, pi.")
    original = manager.transcribe

    async def spy(*a, **k):
        asked.update(k)
        return await original(*a, **k)

    manager.transcribe = spy
    speech = RoomSpeech(
        manager=manager,
        scope=WorkspaceScope.system(uuid4(), uuid4(), frozenset(), "t"),
        session=Session(Settings(mode="speak")),
        out=Out(),
        customers=lambda: 1,
        someone_speaking=lambda: False,
        clock=lambda: 100.0,
    )
    assert await speech.hear(Turn("g_1", b"\x10\x00" * 48000, 48000, 0.0, 1.0)) == ""
    assert asked["prompt"].startswith(room_speech.STT_HINT) and "Lahore" in asked["prompt"]


def test_what_pi_noted_never_goes_back_into_the_speech_to_text_prompt():
    """Found live: a wrong note ("platform") was sent as the prompt, so every later turn was
    written as 'a platform where ...' whatever the person said."""
    manager = Manager()
    speech, _, _, session = build(manager)
    session.facts.append("sells a platform for users")
    prompt = speech.stt_prompt()
    assert "platform" not in prompt
    assert "dukaan" not in prompt and "Lahore" in prompt and prompt.startswith(room_speech.STT_HINT)


async def test_pi_reports_what_it_did_after_the_disclosure_and_after_a_spoken_turn():
    seen = []

    async def keep(session):
        seen.append((session.disclosed, session.spoken))

    manager = Manager(heard="pi hello there my friend")
    speech = RoomSpeech(
        manager=manager,
        scope=WorkspaceScope.system(uuid4(), uuid4(), frozenset(), "t"),
        session=Session(Settings(mode="speak")),
        out=Out(),
        customers=lambda: 1,
        someone_speaking=lambda: False,
        clock=lambda: 100.0,
        on_state=keep,
    )
    await speech.on_turn(Turn("g_1", b"\x10\x00" * 48000, 48000, 0.0, 1.0))
    assert seen == [(True, 1)]


async def test_a_session_restored_after_a_restart_does_not_introduce_itself_again():
    manager = Manager(heard="pi what do you think about my shop")
    speech = RoomSpeech(
        manager=manager,
        scope=WorkspaceScope.system(uuid4(), uuid4(), frozenset(), "t"),
        session=Session(
            Settings(mode="speak"),
            disclosed=True,
            spoken=4,
            history=[voice.Said(True, voice.opening())],  # as the agent restores it
        ),
        out=Out(),
        customers=lambda: 1,
        someone_speaking=lambda: False,
        clock=lambda: 100.0,
    )
    assert await speech.on_turn(Turn("g_1", b"\x10\x00" * 48000, 48000, 0.0, 1.0)) == "spoke"
    assert manager.tts[0][0] != voice.opening()
    assert speech.session.spoken == 5


async def test_a_restored_emergency_stop_keeps_pi_silent():
    manager = Manager(heard="pi are you there")
    speech = RoomSpeech(
        manager=manager,
        scope=WorkspaceScope.system(uuid4(), uuid4(), frozenset(), "t"),
        session=Session(Settings(mode="speak"), disclosed=True, halted=True),
        out=Out(),
        customers=lambda: 1,
        someone_speaking=lambda: False,
        clock=lambda: 100.0,
    )
    assert await speech.on_turn(Turn("g_1", b"\x10\x00" * 48000, 48000, 0.0, 1.0)) == "halted"
    assert manager.tts == []


async def test_the_room_is_told_when_pi_thinks_speaks_and_listens_again():
    phases, said = [], []

    async def on_phase(phase):
        phases.append(phase)

    async def on_say(line):
        said.append((line, tuple(phases)))

    speech, manager, _, _ = build(on_phase=on_phase, on_say=on_say)
    await speech.on_turn(turn())  # the disclosure is ready-made: no thinking
    assert phases == ["speaking", "listening"]
    assert said[0][0] == voice.opening() and said[0][1] == ("speaking",)  # shown as it starts
    phases.clear()
    await speech.on_turn(turn())  # an answer has to be worked out first
    assert phases == ["thinking", "speaking", "listening"]
    assert said[1] == ("That sounds slow to me.", ("thinking", "speaking"))
    assert speech.phase == "listening"


async def test_silence_after_thinking_does_not_leave_pi_showing_thinking():
    phases = []

    async def on_phase(phase):
        phases.append(phase)

    speech, manager, _, _ = build(on_phase=on_phase)
    await speech.on_turn(turn())
    phases.clear()
    manager.fail_tts = True  # the answer is worked out but cannot be spoken
    await speech.on_turn(turn())
    assert phases[0] == "thinking" and phases[-1] == "listening" and speech.phase == "listening"


async def test_a_phase_or_subtitle_that_cannot_be_sent_never_stops_pi():
    async def broken(*_args):
        raise RuntimeError("provider down")

    speech, _, out, session = build(on_phase=broken, on_say=broken)
    assert await speech.on_turn(turn()) == "disclosed"
    assert session.disclosed and out.written


async def test_repair_asks_once_to_repeat_only_after_the_disclosure_and_only_when_switched_on(
    monkeypatch,
):
    """A person spoke clearly but speech-to-text wrote nothing: pi says so once, politely."""
    from app.modules.pi_meetings import room_speech

    speech, manager, out, session = build(Manager(heard=""))
    # off by default: silence, as before
    assert await speech.on_turn(turn()) == "unheard"
    assert manager.tts == []

    monkeypatch.setenv("ROOM_REPAIR", "1")
    session.disclosed = False  # the AI disclosure always comes first
    assert await speech.on_turn(turn()) == "unheard"
    assert manager.tts == []

    session.disclosed = True
    assert await speech.on_turn(turn()) == "repaired"
    assert manager.tts[-1][0] == room_speech.REPAIR_LINES["en"]
    assert room_speech.REPAIR_LINES["en"].endswith("?")  # one question, last
    # not again at once, and never more than the cap
    assert await speech.on_turn(turn()) == "unheard"
    assert session.repairs == 1


async def test_words_that_were_only_in_the_prompt_are_not_taken_as_said():
    """Found live: a faint turn came back as the prompt's own words, once the whole prompt."""
    for heard in ("Lahore Karachi Islamabad", "Workzap, pi. Lahore, Karachi, Islamabad, Quetta."):
        speech, _, _, _ = build(Manager(heard=heard))
        assert await speech.hear(Turn("g_1", b"\x10\x00" * 48000, 48000, 0.0, 1.0)) == ""


async def test_a_short_real_answer_made_of_prompt_words_is_kept():
    """'Lahore' as the answer to 'which city?', or 'pi' alone, is real speech."""
    for heard in ("Lahore", "pi", "Lahore Karachi"):
        speech, _, _, _ = build(Manager(heard=heard))
        assert await speech.hear(Turn("g_1", b"\x10\x00" * 48000, 48000, 0.0, 1.0)) == heard


async def test_a_line_pi_was_cut_off_in_is_kept_only_as_far_as_it_was_heard():
    """pi must not believe it told the customer words they never heard (room_heard)."""
    speech, manager, out, session = build()

    class CutOut(Out):
        async def write(self, pcm, rate):
            await super().write(pcm, rate)
            speech.barge_in()

    speech.out = CutOut()
    await speech.on_turn(turn())
    spoken = [h.text for h in session.history if h.pi]
    # the first line pi says is the disclosure; cut after a piece, only its start was heard
    assert spoken and all("What does your business do" not in line for line in spoken)
    assert spoken[0].endswith("\u2026") and spoken[0].startswith("Hi, I'm")


async def test_with_the_short_flag_only_two_sentences_are_spoken_and_the_rest_is_written():
    long = (
        "That sounds slow to me. Waiting costs you time. "
        "Many shops feel this. Which part hurts most?"
    )
    speech, manager, out, session = build(Manager(reply=long), intake=False)
    session.settings = Settings(mode="speak", fast=frozenset({"short"}))
    written = []

    async def on_line(who, words):
        written.append(words)

    speech.on_line = on_line
    await speech.on_turn(turn())  # the disclosure, said whole
    written.clear()
    await speech.on_turn(turn())
    assert manager.tts[-1][0] == "That sounds slow to me. Which part hurts most?"
    # the spoken line is recorded first, the written remainder after it
    assert written[-2:] == [
        "That sounds slow to me. Which part hurts most?",
        "Waiting costs you time. Many shops feel this.",
    ]


async def test_without_the_flag_the_whole_reply_is_spoken():
    long = (
        "That sounds slow to me. Waiting costs you time. "
        "Many shops feel this. Which part hurts most?"
    )
    speech, manager, out, session = build(Manager(reply=long))
    await speech.on_turn(turn())
    await speech.on_turn(turn())
    assert manager.tts[-1][0] == long
