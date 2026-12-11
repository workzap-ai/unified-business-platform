"""What happens to one finished spoken turn in a video room: hear it, decide, speak (or stay quiet).

turn -> speech to text -> redact -> `room_turns.decide` -> the words (the AI disclosure composed in
code for pi's first turn, then `voice.reply_to`, which runs the reply linter and the safe line) ->
(an emergency is answered first, with the fixed emergency numbers, and then pi stops the flow)
-> text to speech -> audio to the room, in small pieces so that anyone
who starts talking, or a mute, cuts pi off at the next piece.

Everything outside is injected (the AI gateway, the audio output, the clock), so the whole path is
unit-tested without the video provider's SDK. No audio is stored: a turn is transcribed and dropped.
"""

import asyncio
import io
import logging
import os
import re
import time
import wave
from array import array
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.ai.errors import GatewayUnavailable
from app.modules.pi import safety
from app.modules.pi.memory_ledger import redacted
from app.modules.pi_meetings import (
    agent_voices,
    meeting_memory,
    room_brief,
    room_denoise,
    room_heard,
    room_latency,
    room_ledger,
    room_noise,
    room_recall,
    room_turns,
    voice,
)
from app.modules.pi_meetings.recording_routes import join_spoken_digits
from app.modules.pi_meetings.room_turns import Mode, RoomState, Utterance
from app.modules.pi_meetings.room_vad import Turn, rms
from app.shared.scope import WorkspaceScope

logger = logging.getLogger(__name__)

STT_ALIAS = "stt_live"
# speech-to-text writes "pi" as "hi", "pie" or "bye"; a spelling hint fixes most of it
STT_HINT = "Workzap, pi."
# places and common words people in these calls say: speech-to-text writes them right
# more often when it has seen them (found live: Lahore was written 'Lourdes')
STT_PLACES = "Lahore, Karachi, Islamabad, Rawalpindi, Faisalabad, Multan, Peshawar, Quetta."
# No business or trade words go in the prompt: on a faint or noisy turn the model writes the
# prompt back as if it was said (found live: "kapron ki dukaan" appeared when nobody said it).
STT_VOCAB = ""
# a turn whose loudest moment stayed under this was room noise or a breath, not speech
# (live test 18: sentences like 'I'm a ... idiot' were written out of silence)
STT_MIN_PEAK = 650
STT_HINT_ECHOES = frozenset({"workzap pi", "pi workzap"})
STT_PURPOSE = "meeting_room_stt"
SCREEN_WAIT_S = 5.0  # asked what it sees with nothing known yet, pi waits this long for a look
_PROMPT_WORDS = frozenset(re.findall(r"[a-z]+", f"{STT_HINT} {STT_PLACES} {STT_VOCAB}".lower()))
STT_RATE = 16000  # a turn is sent to speech to text at this rate
TTS_RATE = 24000  # the rate of raw speech from the text to speech service
# a person's short pieces of one sentence are joined for this long (a pause ends a turn at 0.65 s,
# and people pause inside a sentence): pi answers the whole sentence, not its first breath
CARRY_S = 10.0
# when someone is still talking at the moment pi is ready, pi waits this long for them to
# finish instead of throwing its answer away
START_WAIT_S = 2.0
FILLER_WORDS = 5  # a turn of at least this many words gets a short "mm-hm" while pi thinks
FALLBACK_QUIET_S = 15.0  # a safe-line reply within this long of pi speaking is not said
CARRY_REASONS = frozenset({"someone_speaking", "not_addressed"})
CARRY_CHARS = 600
# how pi sounds: a text-to-speech model that takes instructions is told the tone, the pace and,
# for Urdu, the accent; the line's script picks which (Urdu or Arabic letters mean Urdu)
STYLE_EN = (
    "Speak like a warm, real person on a call, not an announcer: natural rhythm, small breaths "
    "and pauses between thoughts, a gentle smile in the voice and slight changes in pitch. "
    "Calm, attentive, never robotic and never rushed."
)
STYLE_UR = (
    "Speak natural, warm Pakistani Urdu with a native accent, like a kind and attentive person "
    "on a call: calm conversational pace, small breaths and pauses, a gentle tone and slight "
    "changes in pitch. Never robotic."
)
# a listener's small sounds ("mm-hm"): very short, low and quiet, never louder than speech
STYLE_SOFT = (
    "A very quiet, low, warm listening sound of a person paying close attention, like a soft "
    "hum of agreement. Under one second, gentle, never louder than normal speech."
)
NODS = {
    "en": ("Mm-hm.", "Uh-huh.", "Mm.", "Mm-hm.", "Right."),
    "ur": ("ہوں۔", "جی۔", "ہمم۔", "جی جی۔", "اچھا۔"),
}
NUDGE_AFTER_S = 20.0  # pi asked and nobody answered for this long: one gentle 'take your time'
NUDGE_CAP = 4  # per call
NUDGE_LINES = {"en": "Take your time.", "ur": "آپ آرام سے بتائیں۔"}
# a person spoke clearly but speech-to-text wrote nothing: say so once, politely,
# instead of staying silent as if nobody had spoken (voice-agent guides: ask again, but
# never again and again). Off unless ROOM_REPAIR=1; only after the AI disclosure.
REPAIR_LINES = {
    "en": "Sorry, I did not quite catch that. Could you say it once more?",
    "ur": "معاف کیجیے گا، مجھے آواز صاف نہیں آئی۔ کیا آپ ایک بار پھر کہہ سکتے ہیں؟",
}
REPAIR_MIN_S = 1.0  # a shorter sound is a cough or a breath, not a sentence
REPAIR_GAP_S = 20.0
REPAIR_CAP = 2  # per call
PACE_LEAD_S = 0.4  # how much audio pi keeps queued ahead of the clock
BARGE_S = 0.6  # a person must voice this much (pauses do not count) to stop pi; a "hmm" is shorter
# pi's first second is not interruptible, and neither is the AI disclosure: a customer's mic that
# picks pi's own voice up (or a turn already running when pi began) must not cut it off at once
BARGE_GRACE_S = 1.2
FILLER_AFTER_S = 1.0  # a sound like 'mm-hm' only when the answer takes longer than this
INTRO_AFTER_S = 4.0  # a silent customer who spoke first gets the introduction on its own
SUMMARY_EVERY = 8  # pi's answers between two summaries of the call
NOD_GAP_S = 9.0  # at least this long between two nods
NOD_CAP = 12  # nods in one call
NOD_ACTIVE_S = 60.0  # pi nods only while it is in the conversation (it spoke this recently)
ARABIC_SCRIPT = re.compile(r"[؀-ۿ]")
# letters of scripts nobody in these calls writes (Devanagari, Cyrillic, Greek, CJK, Thai, Hangul)
_FOREIGN = re.compile("[ऀ-ॿЀ-ӿͰ-Ͽ一-鿿฀-๿가-힯]")


def wrong_script(text: str) -> bool:
    """True when a transcript is mostly in a script no speaker here uses: a wrong guess of the
    language, not what was said. A stray foreign letter or two in a Latin or Urdu line is fine."""
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return False
    return len(_FOREIGN.findall(text)) / len(letters) > 0.3


SENTENCE_END = re.compile(r"(?<=[.!?؟۔])\s+")
MIN_CHUNK_CHARS = 24  # a shorter piece is joined to the next: tiny audio clips sound choppy
MAX_CHUNKS = 4  # the rest goes in the last one: a handful of calls at once, not a dozen


def split_sentences(text: str) -> list[str]:
    """The sentences of a reply that is about to be spoken, for making their audio at once. Short
    ones are joined to the next. A reply with one sentence stays whole (the same call as before)."""
    chunks: list[str] = []
    carry = ""
    for sentence in SENTENCE_END.split(text.strip()):
        carry = f"{carry} {sentence}".strip()
        if len(carry) >= MIN_CHUNK_CHARS and len(chunks) < MAX_CHUNKS - 1:
            chunks.append(carry)
            carry = ""
    if carry:
        # a short closing question keeps its own piece: inside one long Urdu line the speech
        # service dropped it (found live: "... AI اسسٹنٹ۔ آپ کیسے ہیں؟" was heard without the
        # question, though it was in the captions)
        if chunks and len(carry) < MIN_CHUNK_CHARS and not carry.endswith(("?", "؟")):
            chunks[-1] = f"{chunks[-1]} {carry}"
        else:
            chunks.append(carry)
    return chunks or [text]


# an early reading counts for the whole turn when what came after it is only a pause
EARLY_TAIL_S = 1.5
EARLY_TAIL_RMS = 200.0
SPEECH_CACHE_MAX = 32  # fixed lines (the introduction) are kept as audio so they start at once
PIECE_S = 0.2  # pi's audio goes out in pieces this long; a cut-off takes effect at the next one
HEARD_CHARS = 600
SAFETY_CHARS = 580  # the emergency line must fit one spoken turn (the gateway refuses 600+)


_SPEECH_CACHE: dict[tuple[str, str, str], bytes] = {}


class AudioOut(Protocol):
    """Where pi's voice goes: the room's audio track."""

    async def write(self, pcm: bytes, sample_rate: int) -> None: ...

    async def flush(self) -> None: ...


@dataclass
class Settings:
    mode: Mode = "off"
    intake: bool = False
    language: str = ""
    voice: str = "marin"
    # the call's ledger of what is known and asked, the repeat and grounding guards and the
    # room's solution requests (workspace flag meeting_room_smart; off by default)
    smart: bool = False
    # lead mode (workspace flag meeting_room_lead): pi asks only within a question budget and
    # moves the call forward itself; it uses the ledger even when `smart` is off
    lead: bool = False
    # the voice upgrades the workspace turned on (room_agent_claim.VOICE_FLAGS short names):
    # stream, echo, nvad, smart_turn, denoise. Empty means the code path of before, unchanged.
    fast: frozenset[str] = frozenset()


@dataclass
class Session:
    """What pi remembers of this one call."""

    settings: Settings
    muted: bool = False
    disclosed: bool = False
    halted: bool = False  # an emergency was voiced: pi says the numbers once and then stops
    spoken: int = 0
    ideas: int = 0  # free suggestions given in this call (capped by voice.IDEA_CAP)
    # the language the person asked pi to speak ("Urdu mein bolo"): it holds until they ask again
    language_pref: str = ""
    # a solution was asked for in a piece of speech that was held and joined to a later one, where
    # the words may no longer show it: it is answered at the next reply
    wants_solution: bool = False
    facts: list[str] = field(default_factory=list)  # what they told pi in this call, in few words
    last_spoke_at: float | None = None
    nods: int = 0
    agent_key: str = "pi"  # the meeting's agent (its character is shown in the room)
    # what pi suggested (and what was turned down) so it never repeats itself, and the
    # older part of a long call in a few lines (the model only sees the last dozen)
    idea_log: list[str] = field(default_factory=list)
    rejected: list[str] = field(default_factory=list)
    idea_pending: bool = False  # pi's last answer was a suggestion: how do they take it?
    summary: str = ""
    since_summary: int = 0
    waiting: dict[str, list[str]] = field(default_factory=dict)  # heard, not yet answered
    nudges: int = 0
    repairs: int = 0
    last_repair_at: float | None = None
    nudged_for: float | None = None  # the pi line a nudge was already made for
    first_unheard_at: float | None = (
        None  # first short customer turn pi let pass, before its introduction
    )
    # the customer who called pi by name: alone with pi, their next turns are talk with pi
    # (found live: pi asked "what does your business do?", the answer did not say "pi", and
    # pi stayed silent for the rest of the call)
    engaged_with: str | None = None
    slow: bool = False  # the person asked pi to slow down: the voice is told so
    since_recap: int = 0  # pi's answers since it last summed up what it understood
    persona: str = ""  # the meeting's agent: focus and tone, below the rules (agents.py)
    last_nod_at: float | None = None
    history: list[voice.Said] = field(default_factory=list)
    ledger: room_ledger.Ledger = field(default_factory=room_ledger.Ledger)
    # the last words of a person pi did not answer yet, with when they were said
    carry: dict[str, tuple[str, float]] = field(default_factory=dict)


def resample(pcm: bytes, src: int, dst: int) -> bytes:
    """16-bit mono PCM from one rate to another: averaging down, repeating up. Only whole-number
    ratios are used here (48000 to 16000, 24000 to 48000); any other pair comes back unchanged."""
    samples = array("h")
    samples.frombytes(pcm[: len(pcm) - len(pcm) % 2])
    if src == dst or not samples:
        return samples.tobytes()
    if src % dst == 0:
        step = src // dst
        out = array(
            "h",
            (
                sum(samples[i : i + step]) // len(samples[i : i + step])
                for i in range(0, len(samples), step)
            ),
        )
        return out.tobytes()
    if dst % src == 0:
        up = dst // src
        return array("h", (s for s in samples for _ in range(up))).tobytes()
    return samples.tobytes()


def wav(pcm: bytes, rate: int) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(pcm)
    return buffer.getvalue()


class RoomSpeech:
    def __init__(
        self,
        *,
        manager: Any,
        scope: WorkspaceScope,
        session: Session,
        out: AudioOut,
        customers: Callable[[], int],
        someone_speaking: Callable[[], bool],
        clock: Callable[[], float],
        is_muted: Callable[[], Awaitable[bool]] | None = None,
        what_i_know: Callable[[], dict[str, Any]] | None = None,
        on_line: Callable[[str, str], Awaitable[None]] | None = None,
        on_state: Callable[[Session], Awaitable[None]] | None = None,
        on_screen: Callable[[], str] | None = None,
        on_say: Callable[[str], Awaitable[None]] | None = None,
        on_phase: Callable[[str], Awaitable[None]] | None = None,
        on_output: Callable[[bytes, int], None] | None = None,
    ) -> None:
        self.manager = manager
        self.scope = scope
        self.session = session
        self.out = out
        self.customers = customers
        self.someone_speaking = someone_speaking
        self.clock = clock
        self.is_muted = is_muted
        self.what_i_know = what_i_know
        self.on_screen = on_screen  # one sentence on what a shared screen shows, or ''
        self.on_line = (
            on_line  # (speaker_id, text) for every line heard and said, for the transcript
        )
        self.on_state = on_state  # told after every turn that changed what pi has done
        # told the moment pi STARTS to say a line (the room shows it as a subtitle while it is
        # heard, not only after it was said), and whenever pi's state changes: 'listening',
        # 'thinking' (it is working out an answer) or 'speaking'
        self.on_say = on_say
        self.on_phase = on_phase
        # told every piece of pi's voice sent to the room (16-bit mono PCM and its rate): the echo
        # reference of room_echo.py learns what pi's own voice looks like from it
        self.on_output = on_output
        self.phase = "listening"
        self._thinking = False
        # is THIS person talking again? (set by the room; by default: anyone talking)
        self.speaker_active: Callable[[str], bool] = lambda _speaker: self.someone_speaking()
        self._lock = asyncio.Lock()
        self._side: set[asyncio.Task[None]] = set()  # work done after a turn
        self._out_lock = asyncio.Lock()  # one voice at a time: nothing is written over another
        # True in the real agent: audio is written in real time, so `speaking` stays true
        # for as long as pi is heard and a person talking can stop it (tests write at once)
        self.pace = False
        # can pi look at shared screens in this deployment, and what does it see right now:
        # (a screen is shared, one sentence about it). Set by the room agent.
        self.can_see_screen = False
        self.screen: Callable[[], tuple[bool, str]] = lambda: (False, "")
        # asks the sight to look at the next frame now (set by the room agent when pi can look)
        self.look_now: Callable[[], None] | None = None
        # what pi learned about the public site or product on the shared screen (set by the agent)
        self.screen_about: Callable[[], str] = lambda: ""
        # the name a participant typed on the join page, by user id ('' unknown); an empty id
        # means the one customer in the room. Set by the room agent.
        self.name_of: Callable[[str], str] | None = None
        self._greeted = ""  # the join name pi greeted with: spoken, never stored
        # the public site's domain the screen look named, if any (set by the room agent)
        self.screen_site: Callable[[], str] = lambda: ""
        self._cut = asyncio.Event()
        self._progress: tuple[int, float] = (0, 0.0)  # parts played whole, share of the next one
        self.speaking = False
        self._pre: dict[str, tuple[bytes, asyncio.Task[str]]] = {}  # early readings by speaker
        self._began = 0.0  # monotonic time pi began the line it is saying
        self._protected = False  # the line being said is the AI disclosure

    async def _phase(self, phase: str) -> None:
        """Tell the room what pi is doing now. A failure to tell never stops pi."""
        if phase == self.phase:
            return
        self.phase = phase
        if self.on_phase is not None:
            try:
                await self.on_phase(phase)
            except Exception:  # noqa: BLE001
                logger.warning("room_phase_not_sent")

    def barge_ready(self, talking_s: float) -> bool:
        """True when a person has talked long enough, and pi has been speaking long enough, that
        pi should stop. A mute does not use this: it calls `barge_in` at once."""
        return (
            self.speaking
            and not self._protected
            and talking_s >= BARGE_S
            and time.monotonic() - self._began >= BARGE_GRACE_S
        )

    def barge_in(self) -> None:
        """Someone started talking: pi stops at the next piece."""
        if self.speaking:
            self._cut.set()

    def _background(self, work: Awaitable[None]) -> None:
        """Run something after the turn without making the person wait for it."""
        task = asyncio.ensure_future(work)
        self._side.add(task)
        task.add_done_callback(self._side.discard)

    async def _summarise(self) -> None:
        state = self.session
        text = await voice.summarise(
            self.manager, self.scope, state.history, state.facts, state.summary
        )
        if text:
            state.summary = text
            await self._persist()

    async def nod(self) -> bool:
        """A small "mm-hm" while a person is still talking, so they feel listened to. Only after
        pi has told them it is an AI, only while pi is in the conversation, never while pi is
        speaking, muted or halted, and not more often than NOD_GAP_S. It is not a turn: not kept
        in the history or the transcript, and a person talking does not cut it."""
        state = self.session
        now = self.clock()
        if (
            state.settings.mode != "speak"
            or not state.disclosed
            or state.halted
            or self.speaking
            or state.nods >= NOD_CAP
            or state.last_spoke_at is None
            or now - state.last_spoke_at > NOD_ACTIVE_S
            or (state.last_nod_at is not None and now - state.last_nod_at < NOD_GAP_S)
            or await self._muted()
        ):
            return False
        lang = state.language_pref or voice.reply_language(
            state.history, "", state.settings.language
        )
        options = NODS["en" if lang == "en" else "ur"]
        line = options[state.nods % len(options)]
        state.nods += 1
        state.last_nod_at = now
        audio = await self._speech(line, STYLE_SOFT)
        if audio is None or await self._muted() or self._out_lock.locked():
            return False
        pcm = resample(audio, TTS_RATE, TTS_RATE * 2)
        piece = int(TTS_RATE * 2 * PIECE_S) * 2
        async with self._out_lock:
            for i in range(0, len(pcm), piece):
                await self.out.write(pcm[i : i + piece], TTS_RATE * 2)
        return True

    async def _intro_alone(self, now: float) -> bool:
        """A customer spoke first, pi let short pieces pass, and then nobody said anything more:
        after INTRO_AFTER_S pi introduces itself on its own instead of waiting for the next piece
        of speech (live test 17: pi came in 28 s after the first 'hello')."""
        state = self.session
        if (
            state.settings.mode != "speak"
            or not state.settings.intake
            or state.disclosed
            or state.halted
            or state.first_unheard_at is None
            or now - state.first_unheard_at < INTRO_AFTER_S
            or self.speaking
            or self.someone_speaking()
            or self.customers() < 1
            or self._lock.locked()
            or await self._muted()
        ):
            return False
        async with self._lock:
            if state.disclosed or self.someone_speaking():
                return False
            language = voice.opening_language("", state.settings.language)
            said = await self._say(
                voice.late_opening(language, self.session.agent_key, self._only_person())
            )
            if said in ("none", "cut"):
                return False
            state.disclosed = True
            await self._persist()
            return True

    async def nudge(self) -> bool:
        """One gentle "Take your time." when pi's last line was a question and nobody has said a
        word for NUDGE_AFTER_S: a silent customer is thinking, not gone, and a silent room feels
        broken. Once per question, a few times a call, never while anyone is speaking, never when
        muted. Not a turn: not kept in the history or the transcript."""
        state = self.session
        now = self.clock()
        if await self._intro_alone(now):
            return True
        if (
            state.settings.mode != "speak"
            or not state.disclosed
            or state.halted
            or self.speaking
            or self.someone_speaking()
            or self.customers() < 1
            or state.nudges >= NUDGE_CAP
            or state.last_spoke_at is None
            or state.nudged_for == state.last_spoke_at
            or now - state.last_spoke_at < NUDGE_AFTER_S
            or not state.history
            or not state.history[-1].pi
            or not state.history[-1].text.rstrip().endswith(("?", "؟"))
            or await self._muted()
        ):
            return False
        state.nudged_for = state.last_spoke_at
        state.nudges += 1
        lang = state.language_pref or voice.reply_language(
            state.history, "", state.settings.language
        )
        line = NUDGE_LINES["en" if lang == "en" else "ur"]
        nudge_style = STYLE_UR if lang != "en" else STYLE_EN
        if who := agent_voices.character_for(self.session.agent_key):
            nudge_style += " " + who
        audio = await self._speech(line, nudge_style)
        if audio is None or await self._muted() or self.someone_speaking():
            return False
        pcm = resample(audio, TTS_RATE, TTS_RATE * 2)
        piece = int(TTS_RATE * 2 * PIECE_S) * 2
        for i in range(0, len(pcm), piece):
            if self.someone_speaking():
                await self.out.flush()
                break
            await self.out.write(pcm[i : i + piece], TTS_RATE * 2)
        return True

    async def _speech(self, line: str, style: str) -> bytes | None:
        """The audio of one short fixed line (kept, so a nod costs one call per line, once)."""
        key = (line, self.session.settings.voice, style)
        audio = _SPEECH_CACHE.get(key)
        if audio is None:
            try:
                speech = await self.manager.synthesize(
                    self.scope,
                    line,
                    voice=self.session.settings.voice,
                    audio_format="pcm",
                    instructions=style,
                )
            except (GatewayUnavailable, ValueError):
                logger.warning("room_speech_tts_unavailable")
                return None
            audio = speech.audio
            if len(_SPEECH_CACHE) >= SPEECH_CACHE_MAX:
                _SPEECH_CACHE.pop(next(iter(_SPEECH_CACHE)))
            _SPEECH_CACHE[key] = audio
        return audio

    def _only_person(self, speaker_id: str = "") -> str:
        """The first name a lone customer typed when they joined, to greet them by, or ''. Only
        with exactly one customer in the room: with several, a name could greet the wrong one.
        Remembered so the stored copy of the greeting leaves it out."""
        if self.customers() != 1 or self.name_of is None:
            return ""
        name = voice.first_name(self.name_of(speaker_id))
        logger.info("room_join_name found=%s", bool(name))  # whether, never the name
        if name:
            self._greeted = name
        return name

    async def _fresh_screen(self) -> tuple[bool, str]:
        """What the shared screen shows, after asking the sight for a look now when nothing is
        known yet: waits up to SCREEN_WAIT_S for it (found live: pi answered from a 20-second-old
        cycle, or only 'give me a few seconds')."""
        sharing, note = self.screen()
        if not sharing or note or self.look_now is None:
            return sharing, note
        self.look_now()
        waited = 0.0
        while waited < SCREEN_WAIT_S:
            await asyncio.sleep(0.25)
            waited += 0.25
            sharing, note = self.screen()
            if note or not sharing:
                break
        return sharing, note

    async def _muted(self) -> bool:
        if self.session.muted:
            return True
        return bool(self.is_muted and await self.is_muted())

    def stt_prompt(self) -> str:
        """What speech-to-text is told before each turn: pi's names, common places and trade words.
        What pi itself noted from the call is NOT sent: a wrong note ("platform") came back as
        what the person was heard to say, and every later turn repeated it (found live)."""
        return " ".join(part for part in (STT_HINT, STT_PLACES, STT_VOCAB) if part)

    def prehear(self, turn: Turn) -> None:
        """Start reading a turn that is probably over (its speaker paused), before the pause ends.
        Only with the stream upgrade. The reading is used if the turn then ends with nothing but
        quiet added to it, and dropped (never used) if the person went on talking."""
        if "stream" not in self.session.settings.fast or turn.speaker_id in self._pre:
            return
        task: asyncio.Task[str] = asyncio.ensure_future(self._hear_now(turn))
        self._pre[turn.speaker_id] = (turn.pcm, task)

    async def hear(self, turn: Turn) -> str:
        """The words of one finished turn, redacted. Empty when it could not be read."""
        early = self._pre.pop(turn.speaker_id, None)
        if early is not None:
            pcm, task = early
            tail = turn.pcm[len(pcm) :]
            # the same audio, with only a pause after it: the early reading is this turn's reading
            if (
                turn.pcm.startswith(pcm)
                and len(tail) <= EARLY_TAIL_S * turn.sample_rate * 2
                and rms(tail) < EARLY_TAIL_RMS
            ):
                try:
                    text = await task
                except Exception:  # noqa: BLE001 - fall back to reading it again
                    text = None
                if text is not None:
                    room_latency.count("early_read", 1)
                    return text
            else:
                task.cancel()
                room_latency.count("early_read", 0)
        return await self._hear_now(turn)

    async def _hear_now(self, turn: Turn) -> str:
        if 0 < turn.peak < STT_MIN_PEAK:
            return ""
        pcm = resample(turn.pcm, turn.sample_rate, STT_RATE)
        if "denoise" in self.session.settings.fast:
            pcm = room_denoise.clean(pcm, STT_RATE)  # steady background noise, measured in the turn
        audio = wav(pcm, STT_RATE)
        language = self.session.settings.language or None
        text = ""
        # with no language set the model guesses per turn and wrote Urdu speech in Hindi
        # and Russian letters (found live): such a turn is read once more as Urdu, never kept
        for attempt in (language, "ur"):
            try:
                result = await self.manager.transcribe(
                    self.scope,
                    audio,
                    "audio/wav",
                    alias=STT_ALIAS,
                    purpose=STT_PURPOSE,
                    language=attempt,
                    prompt=self.stt_prompt(),
                )
            except GatewayUnavailable:
                logger.warning("room_speech_stt_unavailable")
                return ""
            text = redacted(join_spoken_digits(result.text or ""), HEARD_CHARS)
            if not wrong_script(text):
                break
            if attempt == "ur":
                return ""  # still in a script nobody here uses: unheard, not a wrong guess
            if language is not None:
                return ""  # a language was named and the model still ignored it
        if re.sub(r"[^a-z]+", " ", text.lower()).strip() in STT_HINT_ECHOES:
            return ""  # the model repeated the hint on a near-silent turn: nobody said it
        words = re.findall(r"[a-z]+", text.lower())
        # only words that were in the prompt: it was written back, not said (found live: the whole
        # prompt, "Workzap, pi. Lahore, Karachi, Islamabad, ...", came back as a turn). A short
        # turn is kept: "pi" alone, or "Lahore" as the answer to "which city?", is real speech
        if len(words) >= 3 and set(words) <= _PROMPT_WORDS:
            return ""
        return text

    async def on_turn(self, turn: Turn) -> str:
        """Handle a finished turn. Returns what happened: the reason pi stayed silent, or
        'disclosed' or 'spoke'. Whatever happens, pi is not left showing 'thinking'."""
        marks = room_latency.start()
        reason = "error"
        try:
            reason = await self._on_turn(turn)
            return reason
        finally:
            room_latency.finish()
            if "stt_done" in marks.at:  # a turn that was read: one line of numbers, never words
                logger.info(room_latency.line(marks, reason))
            self._thinking = False
            if not self.speaking:
                await self._phase("listening")

    async def _repair(self, turn: Turn) -> bool:
        """A clear turn that speech-to-text could not read: ask once to say it again."""
        state = self.session
        now = turn.ended_at
        if (
            os.environ.get("ROOM_REPAIR") != "1"
            or state.settings.mode != "speak"
            or state.muted
            or state.halted
            or not state.disclosed  # the AI disclosure always comes first
            or state.repairs >= REPAIR_CAP
            or turn.ended_at - turn.started_at < REPAIR_MIN_S
            or 0 < turn.peak < STT_MIN_PEAK  # 0 means the loudness is unknown
            or self.speaking
            or (state.last_repair_at is not None and now - state.last_repair_at < REPAIR_GAP_S)
        ):
            return False
        state.repairs += 1
        state.last_repair_at = now
        lang = state.language_pref or voice.reply_language(
            state.history, "", state.settings.language
        )
        return await self._say(REPAIR_LINES["en" if lang == "en" else "ur"]) != "none"

    async def _on_turn(self, turn: Turn) -> str:
        text = await self.hear(turn)
        room_latency.mark("stt_done")
        if not text and await self._repair(turn):
            return "repaired"
        if not text or room_noise.is_invented(text):  # nobody said it: not heard, not kept
            return "unheard"
        if os.environ.get("ROOM_LOG_HEARD") == "1":  # off by default: only for a test room
            logger.info("room_heard %s", text[:160])
        if self.on_line:
            await self.on_line(turn.speaker_id, text)
        # every piece waits here with its words; whoever gets the lock first answers ALL the
        # pieces of this person that are waiting, the rest find nothing left (found live: 59
        # short turns queued behind each other and the answer to a question came 86 s late)
        self.session.waiting.setdefault(turn.speaker_id, []).append(text)
        async with self._lock:
            state = self.session
            now = self.clock()
            pieces = state.waiting.pop(turn.speaker_id, [])
            if not pieces:
                return "merged"
            text = " ".join(pieces)[-CARRY_CHARS:]
            if state.settings.mode == "speak":
                state.language_pref = voice.asked_language(text) or state.language_pref
                state.wants_solution = state.wants_solution or voice.asks_for_solution(text)
            held = state.carry.pop(turn.speaker_id, None)
            heard = text
            if held is not None:
                if now - held[1] <= CARRY_S:
                    heard = f"{held[0]} {text}"[-CARRY_CHARS:]
                else:
                    state.history.append(voice.Said(False, held[0]))  # too old to join
            if state.halted:
                state.history.append(voice.Said(False, heard))
                return "halted"
            emergency = safety.emergency(heard) if state.settings.mode == "speak" else None
            if emergency is not None:
                # an emergency is never left to the model, to the name trigger or to the cooldown;
                # only the host's mute (and the speech cap) still hold
                state.halted = True
                state.history.append(voice.Said(False, heard))
                numbers = safety.emergency_reply(emergency, None, state.settings.language or None)[
                    :SAFETY_CHARS
                ]
                if state.spoken >= room_turns.MAX_SPOKEN:
                    await self._persist()
                    return "cap"
                said_numbers = await self._say(numbers)
                await self._persist()
                return "emergency" if said_numbers == "complete" else "not_spoken"
            decision = room_turns.decide(
                Utterance(turn.speaker_id, heard, True, now),
                RoomState(
                    mode=state.settings.mode,
                    muted=await self._muted(),
                    disclosed=state.disclosed,
                    spoken=state.spoken,
                    last_spoke_at=state.last_spoke_at,
                    someone_speaking=self.someone_speaking() or self.speaking,
                    customers=self.customers(),
                    intake=state.settings.intake,
                    engaged=state.engaged_with == turn.speaker_id,
                    answering=voice.confirm_state(state.history) == "pending",
                    waited_s=0.0
                    if state.disclosed or state.first_unheard_at is None
                    else now - state.first_unheard_at,
                    resumed=state.disclosed
                    and state.last_spoke_at is not None
                    and now - state.last_spoke_at > room_turns.ANSWER_S,
                    replying=bool(state.history)
                    and state.history[-1].pi
                    and state.last_spoke_at is not None
                    and now - state.last_spoke_at <= room_turns.ANSWER_S,
                ),
            )
            if (
                decision.action == "silent"
                and not state.disclosed
                and state.first_unheard_at is None
                and decision.reason == "not_addressed"
                and state.settings.intake
                and not turn.speaker_id.startswith("s_")
            ):
                state.first_unheard_at = now
            if decision.reason == "named" and not turn.speaker_id.startswith("s_"):
                state.engaged_with = turn.speaker_id
            if decision.action == "silent":
                if decision.reason in CARRY_REASONS and not room_turns.is_filler(heard):
                    state.carry[turn.speaker_id] = (heard, now)  # may join this person's next piece
                else:
                    state.history.append(voice.Said(False, heard))
                return decision.reason
            overflow = ""  # the part of a long reply that is written, not said
            block = self.what_i_know() if self.what_i_know else {}
            if decision.action == "disclose":
                # a first name is asked about only when one customer is alone in the room: the
                # question is who it is, and memory stays unused until a clear yes
                name = meeting_memory.first_name(block) if block and self.customers() == 1 else ""
                opening_language = voice.opening_language(heard, state.settings.language)
                already_talking = any(not h.pi for h in state.history) or bool(state.carry)
                agent = self.session.agent_key
                # the name they typed on the join page, only when they are alone with the agent
                person = "" if name else self._only_person(turn.speaker_id)
                if already_talking and not name:
                    line = voice.late_opening(opening_language, agent, person)
                else:
                    line = voice.opening(
                        name=name, language=opening_language, agent_key=agent, person=person
                    )
            else:
                before = voice.confirm_state(state.history)
                answered = voice.confirm_state([*state.history, voice.Said(False, heard)])
                if answered == "denied" and before == "pending":
                    line = voice.NOT_THEM  # not them: memory stays unused for the whole call
                elif (
                    ctrl := voice.control(
                        heard,
                        state.history,
                        state.language_pref
                        or voice.reply_language(state.history, heard, state.settings.language),
                    )
                ) is not None:
                    line = ctrl.line  # asked to repeat, to confirm it is heard, to slow down
                    if ctrl.kind == "site" and self.can_see_screen:
                        sharing, note = await self._fresh_screen()
                        line = voice.site_line(
                            state.language_pref
                            or voice.reply_language(state.history, heard, state.settings.language),
                            sharing,
                            note,
                            self.screen_site(),
                            self.session.agent_key,
                        )
                    if ctrl.kind == "screen" and self.can_see_screen:
                        sharing, note = await self._fresh_screen()
                        line = voice.screen_line(
                            state.language_pref
                            or voice.reply_language(state.history, heard, state.settings.language),
                            sharing,
                            note,
                        )
                    if ctrl.kind in ("slow", "fast"):
                        state.slow = ctrl.kind == "slow"
                else:
                    lang = state.language_pref or voice.reply_language(
                        state.history, heard, state.settings.language
                    )
                    recap = (
                        state.since_recap >= voice.RECAP_EVERY
                        and len(state.facts) >= voice.RECAP_MIN_FACTS
                        and not state.wants_solution
                    )
                    if state.idea_pending:  # how did they take the last suggestion?
                        state.idea_pending = False
                        if voice.rejects(heard) and state.idea_log:
                            state.rejected.append(state.idea_log[-1])
                            del state.rejected[:-8]
                    quick = len(heard.split()) >= FILLER_WORDS and not self.speaker_active(
                        turn.speaker_id
                    )
                    lead = state.settings.lead
                    smart = state.settings.smart or lead
                    if smart:
                        state.ledger.observe_owner(heard)  # a garbled line fills nothing
                    unclear = smart and room_ledger.low_confidence(heard)
                    self._thinking = True
                    await self._phase("thinking")
                    thinking = asyncio.create_task(
                        voice.reply_to(
                            self.manager,
                            self.scope,
                            state.history,
                            heard,
                            language=state.settings.language,
                            what_i_know=block if answered == "confirmed" else {},
                            ideas_given=state.ideas,
                            acknowledged=quick,
                            prefer=state.language_pref,
                            persona=state.persona,
                            recap=recap,
                            ideas_log=state.idea_log,
                            rejected=state.rejected,
                            summary=state.summary,
                            wants_solution=state.wants_solution,
                            learned=state.facts,
                            on_screen=self.on_screen() if self.on_screen else "",
                            sight_on=self.can_see_screen,
                            screen_about=self.screen_about(),
                            agent_key=self.session.agent_key,
                            ledger=state.ledger if smart else None,
                            unclear=unclear,
                            lead=lead,
                        )
                    )
                    if quick:
                        # a human sound only when the answer is slow: with a fast one the
                        # sound and the answer would be two voices in a row
                        done, _ = await asyncio.wait({thinking}, timeout=FILLER_AFTER_S)
                        if not done and "stream" in state.settings.fast:
                            # the sound is made while the answer is still being worked out; if the
                            # answer comes first the sound is dropped unless it already plays
                            sound = asyncio.ensure_future(
                                self._say(voice.filler(lang, state.spoken), filler=True)
                            )
                            await asyncio.wait(
                                {thinking, sound}, return_when=asyncio.FIRST_COMPLETED
                            )
                            if not sound.done():
                                if self.speaking:
                                    await sound  # already playing: let it finish, never cut it
                                else:
                                    sound.cancel()
                        elif not done:
                            await self._say(voice.filler(lang, state.spoken), filler=True)
                    reply = await thinking
                    room_latency.mark("reply_ready")
                    self._thinking = False
                    logger.info(
                        "room_reply lang=%s fallback=%s why=%s idea=%s recap=%s chars=%d",
                        lang,
                        reply.fallback,
                        reply.why or "-",
                        reply.idea,
                        recap,
                        len(reply.text),
                    )
                    line = reply.text
                    if "short" in state.settings.fast and not reply.fallback:
                        # two sentences aloud; the rest is written in the transcript afterwards
                        line, overflow = room_brief.cap(line)
                    if state.wants_solution and (reply.idea or line == voice.solution_line(lang)):
                        state.wants_solution = False  # answered
                    if reply.idea:
                        state.ideas += max(1, reply.idea_count)
                        state.idea_log.append(reply.text[:160])
                        del state.idea_log[:-8]
                        state.idea_pending = True
                    if smart:
                        owners = " ".join([h.text for h in state.history if not h.pi] + [heard])
                        if unclear or not room_ledger.fact_grounded(reply.learned, owners):
                            reply.learned = reply.replaces = ""  # not traceable: not kept
                        state.ledger.observe_fact(reply.learned)
                        state.ledger.record_reply(reply.text)
                    room_recall.merge_fact(state.facts, reply.learned, reply.replaces)
                    state.since_recap += 1
                    state.since_summary += 1
                    if (
                        state.since_summary >= SUMMARY_EVERY
                        and len(state.history) > voice.HISTORY_LINES
                    ):
                        state.since_summary = 0
                        self._background(self._summarise())
                    if recap and not reply.fallback and reply.text.rstrip().endswith(("?", "؟")):
                        state.since_recap = 0  # it summed up and asked: the count starts again
                    if (
                        reply.fallback
                        and state.last_spoke_at is not None
                        and now - state.last_spoke_at <= FALLBACK_QUIET_S
                    ):
                        # the canned "let me think" line right after pi spoke only adds noise
                        state.history.append(voice.Said(False, heard))
                        return "not_spoken"
            if self.speaker_active(turn.speaker_id):
                # they began talking again while pi was thinking: what was heard is only the first
                # half of what they are saying. Hold it, throw this answer away and answer the whole
                # once they stop (found live: pi answered one long sentence twice in a row).
                state.carry[turn.speaker_id] = (heard, now)
                return "someone_speaking"
            state.history.append(voice.Said(False, heard))
            self._protected = decision.action == "disclose"
            try:
                said = await self._say(line)
            finally:
                self._protected = False
            if said == "none":
                return "not_spoken"
            if said == "cut":
                await self._persist()
                return "cut_off"  # a disclosure that was cut off was not made: it is made again
            state.disclosed = True
            if overflow and self.on_line:
                await self.on_line(voice.PI_LABEL, overflow)  # what was not said aloud, in writing
            await self._persist()
            return "disclosed" if decision.action == "disclose" else "spoke"

    async def _persist(self) -> None:
        """Tell the owner of this session what pi has done so far; a failure never stops pi."""
        if self.on_state is None:
            return
        try:
            await self.on_state(self.session)
        except Exception:  # noqa: BLE001
            logger.warning("room_state_not_saved")

    async def _audio_for(self, text: str, style: str) -> bytes | None:
        """The audio (raw 24 kHz mono) of one piece of already-checked text; None when it could not
        be made. Short fixed lines are kept, so the opening starts at once."""
        key = (text, self.session.settings.voice, style)
        audio = _SPEECH_CACHE.get(key)
        if audio is not None:
            return audio
        try:
            speech = await self.manager.synthesize(
                self.scope,
                text,
                voice=self.session.settings.voice,
                audio_format="pcm",
                instructions=style,
            )
        except (GatewayUnavailable, ValueError):
            logger.warning("room_speech_tts_unavailable")
            return None
        made: bytes = speech.audio
        if len(text) <= 220:  # fixed lines repeat across calls; long replies do not
            if len(_SPEECH_CACHE) >= SPEECH_CACHE_MAX:
                _SPEECH_CACHE.pop(next(iter(_SPEECH_CACHE)))
            _SPEECH_CACHE[key] = made
        return made

    async def _play(
        self, made: Sequence["asyncio.Future[bytes | None]"], first: bytes, filler: bool
    ) -> tuple[bool, bool]:
        """Play the audio of each part in order, a piece at a time. Returns (finished, spoke):
        finished when every part went out, spoke when anything did. A cut, a mute or someone
        talking stops it at the next piece; a part that could not be made ends it there."""
        piece = int(TTS_RATE * 2 * PIECE_S) * 2  # bytes
        spoke = False
        self._progress = (0, 0.0)
        loop = asyncio.get_running_loop()
        began = loop.time()
        n = 0
        for index, task in enumerate(made):
            if index == 0:
                audio: bytes | None = first
            else:
                if not task.done():
                    # the next sentence is not ready: the clock for pacing starts again from here
                    audio = await task
                    began = loop.time() - n * PIECE_S
                else:
                    audio = task.result()
                if audio is None:
                    self._progress = (index, 0.0)
                    return False, spoke
            assert audio is not None
            pcm = resample(audio, TTS_RATE, TTS_RATE * 2)
            for i in range(0, len(pcm), piece):
                # re-checked before every piece, the first included: synthesis takes seconds, and
                # someone may have started talking meanwhile
                if self._cut.is_set() or self.someone_speaking() or await self._muted():
                    await self.out.flush()
                    self._progress = (index, i / max(len(pcm), 1))
                    return False, spoke
                await self.out.write(pcm[i : i + piece], TTS_RATE * 2)
                if self.on_output is not None:
                    self.on_output(pcm[i : i + piece], TTS_RATE * 2)
                spoke = True
                if not filler:
                    room_latency.mark("audio_out")
                n += 1
                if self.pace:  # stay only PACE_LEAD_S ahead of what is being heard
                    ahead = began + n * PIECE_S - PACE_LEAD_S - loop.time()
                    if ahead > 0:
                        await asyncio.sleep(ahead)
        if self.pace:
            await asyncio.sleep(PACE_LEAD_S)  # the last of it is still playing
        return True, spoke

    async def _say(self, line: str, *, filler: bool = False) -> str:
        """Speak one line. 'complete' when every piece went out, 'cut' when it was stopped part of
        the way (by a mute or a person talking), 'none' when nothing was said. A filler (a short
        human sound) is not a turn: it is not counted, not kept in the history or the transcript."""
        if not line or await self._muted():
            return "none"
        if not filler:
            room_latency.mark("reply_ready")  # a fixed line (the opening) has no model step
        style = STYLE_SOFT if filler else STYLE_UR if ARABIC_SCRIPT.search(line) else STYLE_EN
        if not filler and (who := agent_voices.character_for(self.session.agent_key)):
            style += " " + who  # sounds like its own person
        if self.session.slow and not filler:
            style += " Speak noticeably slower and clearer than usual, with longer pauses."
        # one piece of audio for the whole line, or (with the stream upgrade, off by default) one
        # per sentence, all being made at once: the first is played while the others are made.
        # The text was gated whole BEFORE this point; only the audio is made sentence by sentence.
        stream = "stream" in self.session.settings.fast and not filler
        parts = split_sentences(line) if stream else [line]
        made = [asyncio.ensure_future(self._audio_for(part, style)) for part in parts]
        spoke = False
        finished = False
        try:
            audio = await made[0]
            if audio is None:
                return "none"
            if not filler:
                room_latency.mark("tts_ready")
                room_latency.count("sentences", len(parts))
            self._cut.clear()
            waited = 0.0
            while self.someone_speaking() and waited < START_WAIT_S and not self._cut.is_set():
                await asyncio.sleep(0.1)
                waited += 0.1
            await self._out_lock.acquire()
            self.speaking = True
            self._began = time.monotonic()
            await self._phase("speaking")
            if self.on_say is not None and not filler:
                try:
                    await self.on_say(line)  # the subtitle appears as pi starts to speak
                except Exception:  # noqa: BLE001
                    logger.warning("room_say_not_shown")
            try:
                finished, spoke = await self._play(made, audio, filler)
            finally:
                self.speaking = False
                self._out_lock.release()
                # a filler sound while the answer is still being worked out goes back to 'thinking'
                await self._phase("thinking" if self._thinking else "listening")
        finally:
            for task in made:
                if not task.done():
                    task.cancel()
        if spoke and filler:
            return "none"
        if spoke:
            self.session.spoken += 1
            self.session.last_spoke_at = self.clock()
            # the person's join name is spoken, never kept: the history and the transcript get
            # the line without it (rule-auditor, 2026-11-30)
            # a line that was cut keeps only the words that were heard (room_heard)
            said_line = line if finished else room_heard.heard_text(parts, *self._progress)
            kept = voice.without_name(said_line, self._greeted)
            if kept:
                self.session.history.append(voice.Said(True, kept))
                if self.on_line:
                    await self.on_line(voice.PI_LABEL, kept)
        if not spoke:
            return "none"
        return "complete" if finished else "cut"
