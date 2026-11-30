"""Sentence by sentence speech (the `stream` voice upgrade): the audio of a gated reply is made per
sentence, all at once, and the first one is played while the others are still being made."""

import asyncio
import time
from types import SimpleNamespace
from uuid import uuid4

from app.modules.pi_meetings import voice
from app.modules.pi_meetings.room_speech import RoomSpeech, Session, Settings, split_sentences
from app.modules.pi_meetings.room_vad import Turn
from app.shared.scope import WorkspaceScope

TWO = "That sounds slow to me, and I understand why. What happens at night when nobody is there?"


class Manager:
    def __init__(self, reply=TWO, delays=None, fail_on=None, llm_delay=0.0):
        self.llm_delay = llm_delay
        self.reply = reply
        self.delays = delays or {}
        self.fail_on = fail_on
        self.tts: list[str] = []
        self.done_at: dict[str, float] = {}

    async def transcribe(self, scope, audio, mime, **kw):
        return SimpleNamespace(text="pi what do you think about my shop")

    async def synthesize(self, scope, text, **kw):
        self.tts.append(text)
        await asyncio.sleep(self.delays.get(text, 0.0))
        if self.fail_on and self.fail_on in text:
            from app.ai.errors import GatewayUnavailable

            raise GatewayUnavailable("down")
        self.done_at[text] = time.monotonic()
        return SimpleNamespace(audio=b"\x01\x00" * 24000)  # one second

    async def complete_structured(self, scope, model, **kw):
        await asyncio.sleep(self.llm_delay)
        return SimpleNamespace(value=model(reply=self.reply))


class Out:
    def __init__(self):
        self.written: list[float] = []
        self.flushes = 0

    async def write(self, pcm, rate):
        self.written.append(time.monotonic())

    async def flush(self):
        self.flushes += 1


def build(manager, *, fast=frozenset({"stream"}), **kw):
    out = Out()
    scope = WorkspaceScope.system(uuid4(), uuid4(), frozenset(), "test")
    session = Session(Settings(mode="speak", fast=fast))
    ticks = iter(range(1000, 100000, 10))
    speech = RoomSpeech(
        manager=manager,
        scope=scope,
        session=session,
        out=out,
        customers=lambda: 1,
        someone_speaking=lambda: False,
        clock=lambda: float(next(ticks)),
        **kw,
    )
    return speech, out, session


def turn():
    return Turn("g_1", b"\x10\x00" * 16000, 16000, 0.0, 1.0, peak=3000)


async def talk(speech):
    assert await speech.on_turn(turn()) == "disclosed"
    speech.session.last_spoke_at = None
    return await speech.on_turn(turn())


def test_split_keeps_one_sentence_whole_and_joins_short_ones():
    assert split_sentences("Ji, sun raha hoon.") == ["Ji, sun raha hoon."]
    assert split_sentences("Yes. Ok. And now a longer sentence follows here.") == [
        "Yes. Ok. And now a longer sentence follows here."
    ]
    two = split_sentences(TWO)
    assert len(two) == 2 and " ".join(two) == TWO


def test_split_knows_urdu_full_stops_and_caps_the_number_of_parts():
    text = "مجھے آپ کی بات سمجھ آ گئی ہے۔ رات کو کوئی جواب کیوں نہیں دیتا؟ " * 6
    parts = split_sentences(text)
    assert 2 <= len(parts) <= 4 and " ".join(parts).split() == text.split()


async def test_off_means_one_call_for_the_whole_reply():
    manager = Manager()
    speech, out, _ = build(manager, fast=frozenset())
    assert await talk(speech) == "spoke"
    assert manager.tts[-1] == TWO and manager.tts.count(TWO) == 1


async def test_on_means_one_call_per_sentence_and_the_same_words_in_order():
    manager = Manager()
    speech, out, session = build(manager)
    assert await talk(speech) == "spoke"
    spoken = manager.tts[len(split_sentences(voice.opening())) :]  # after the opening
    assert len(spoken) == 2 and " ".join(spoken) == TWO
    assert session.history[-1].text == TWO  # the transcript keeps the reply whole


async def test_the_first_sentence_is_played_before_the_last_is_made():
    first, last = split_sentences(TWO)
    manager = Manager(delays={last: 0.4})
    speech, out, _ = build(manager)
    await speech.on_turn(turn())  # the opening
    out.written.clear()
    speech.session.last_spoke_at = None
    started = time.monotonic()
    assert await speech.on_turn(turn()) == "spoke"
    assert out.written[0] - started < 0.3  # audio started before the slow sentence was made
    assert manager.done_at[last] > out.written[0]


async def test_a_reply_that_breaks_a_rule_is_still_replaced_before_any_speech():
    manager = Manager(reply="It costs 5000 rupees. Pay now, how about it?")
    speech, out, _ = build(manager)
    await speech.on_turn(turn())
    speech.session.last_spoke_at = 0.0
    await speech.on_turn(turn())
    spoken = " ".join(manager.tts[1:])
    assert "5000" not in spoken and "pay" not in spoken.lower()


async def test_a_sentence_that_cannot_be_made_ends_the_speech_there():
    first, last = split_sentences(TWO)
    manager = Manager(fail_on="happens at night")
    speech, out, _ = build(manager)
    await speech.on_turn(turn())
    speech.session.last_spoke_at = None
    assert await speech.on_turn(turn()) == "cut_off"
    assert out.written  # the first sentence went out


async def test_if_the_first_sentence_cannot_be_made_nothing_is_said():
    manager = Manager(fail_on="sounds slow")
    speech, out, _ = build(manager)
    await speech.on_turn(turn())
    out.written.clear()
    speech.session.last_spoke_at = None
    assert await speech.on_turn(turn()) == "not_spoken"
    assert not out.written


async def test_a_mute_between_sentences_stops_the_rest():
    manager = Manager()
    speech, out, session = build(manager)
    await speech.on_turn(turn())
    out.written.clear()
    session.last_spoke_at = None

    class Cutting(Out):
        async def write(self, pcm, rate):
            await super().write(pcm, rate)
            if len(self.written) == 3:
                speech.barge_in()

    speech.out = cutting = Cutting()
    assert await speech.on_turn(turn()) == "cut_off"
    assert len(cutting.written) == 3 and cutting.flushes == 1


async def test_a_filler_sound_that_is_not_yet_playing_is_dropped_when_the_answer_is_ready(
    monkeypatch,
):
    from app.modules.pi_meetings import room_speech

    monkeypatch.setattr(room_speech, "FILLER_AFTER_S", 0.05)
    filler = voice.filler("en", 1)
    manager = Manager(
        delays={filler: 0.5}, llm_delay=0.15
    )  # the sound takes longer than the answer
    speech, out, session = build(manager)
    session.disclosed = True
    session.spoken = 1
    session.history.append(voice.Said(True, voice.opening()))
    out.written.clear()
    assert await speech.on_turn(turn()) == "spoke"
    # the answer was spoken, and the slow-to-make filler never was
    assert filler in manager.tts and manager.done_at.get(filler) is None
    first_sentence = split_sentences(TWO)[0]
    assert first_sentence in manager.done_at and len(out.written) >= 10


async def test_with_the_upgrade_off_the_filler_is_still_waited_for(monkeypatch):
    from app.modules.pi_meetings import room_speech

    monkeypatch.setattr(room_speech, "FILLER_AFTER_S", 0.05)
    filler = voice.filler("en", 1)
    manager = Manager(delays={filler: 0.3}, llm_delay=0.15)
    speech, out, session = build(manager, fast=frozenset())
    session.disclosed = True
    session.spoken = 1
    session.history.append(voice.Said(True, voice.opening()))
    assert await speech.on_turn(turn()) == "spoke"
    assert manager.done_at.get(filler) is not None  # as before: the sound was made and said
