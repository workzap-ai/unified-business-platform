"""pi in one video room: the part of the room agent that does not touch the video provider's SDK.

`RoomRun` gets the room's raw audio frames (one person at a time), cuts them into spoken turns,
hands each finished turn to the speech pipeline, tracks who is in the room, and applies the host's
orders (mute, mode, intake) the moment the heartbeat brings them. The SDK glue (`room_agent_sdk`)
only joins the call, feeds frames in here and plays what comes out, so this part is unit-tested on
plain bytes.

Rules that live here: pi never hears itself, a mute cuts pi off at once, a person who is talking
stops pi (barge-in), and at most a few turns are being processed at a time (a flood of turns is
dropped, never queued without limit).
"""

import asyncio
import logging
from array import array
from collections.abc import Callable
from typing import Any

from app.modules.pi_meetings import (
    agent_voices,
    room_echo,
    room_nvad,
    room_smart_turn,
    room_speech,
    room_vad,
)
from app.modules.pi_meetings.room_agent_claim import Orders
from app.modules.pi_meetings.room_echo import EchoReference
from app.modules.pi_meetings.room_speech import RoomSpeech
from app.modules.pi_meetings.room_vad import Turn, TurnCutter

logger = logging.getLogger(__name__)

AGENT_USER = "pi_agent"  # the agent's own id in the room: never s_ (staff) or g_ (guest)
MAX_PENDING = 3  # turns being transcribed or answered at once; more are dropped
ACTIVE_S = 45.0  # a person who sent no sound for this long no longer counts as in the room


def mono(pcm: bytes, channels: int) -> bytes:
    """16-bit interleaved PCM to mono (the average of the channels)."""
    if channels <= 1:
        return pcm
    samples = array("h")
    samples.frombytes(pcm[: len(pcm) - len(pcm) % (2 * channels)])
    return array(
        "h",
        (sum(samples[i : i + channels]) // channels for i in range(0, len(samples), channels)),
    ).tobytes()


class RoomRun:
    def __init__(
        self,
        speech: RoomSpeech,
        *,
        clock: Callable[[], float],
        cutter: TurnCutter | None = None,
        user_id: str = AGENT_USER,
    ) -> None:
        self.speech = speech
        self.clock = clock
        self.user_id = user_id
        self.cutter = cutter or TurnCutter(sample_rate=48000)
        self.people: set[str] = set()
        self.echo = EchoReference()  # pi's own voice as heard back (the echo upgrade; else unused)
        self._echo_seen: dict[str, tuple[int, bool]] = {}  # the last verdict per person
        self._probes: dict[str, room_nvad.VoiceProbe] = {}  # the neural detector, per person
        self._tasks: set[asyncio.Task[Any]] = set()
        self.dropped = 0
        self._ticks = 0
        self.frames: dict[str, int] = {}  # frames heard per person since the last report
        self.seen: dict[str, float] = {}  # when each person last joined or made a sound
        speech.customers = self.customers
        if speech.on_output is None:
            speech.on_output = lambda pcm, rate: self.echo.note_output(pcm, rate, self.clock())
        speech.someone_speaking = self.cutter.speaking
        speech.speaker_active = self.cutter.is_speaking

    def customers(self) -> int:
        """Different people in the room who are not staff (and not pi itself) and who joined or
        made a sound lately. A guest who closed the page keeps a seat at the provider for a while
        and must not make one customer look like a crowd."""
        now = self.clock()
        return sum(
            1
            for p in self.people
            if p != self.user_id
            and not p.startswith("s_")
            and now - self.seen.get(p, 0.0) <= ACTIVE_S
        )

    def joined(self, speaker_id: str) -> None:
        if speaker_id and speaker_id != self.user_id:
            self.people.add(speaker_id)
            self.seen[speaker_id] = self.clock()

    def left(self, speaker_id: str) -> None:
        self.people.discard(speaker_id)
        self._probes.pop(speaker_id, None)
        self.echo.forget(speaker_id)
        turn = self.cutter.flush(speaker_id, self.clock())
        if turn is not None:
            self._start(turn)

    def apply(self, orders: Orders) -> None:
        """The heartbeat's orders. A mute (or leaving speech mode) stops pi mid-sentence."""
        session = self.speech.session
        session.muted = orders.muted or not orders.speak
        session.settings.mode = "speak" if orders.speak else "off"
        session.settings.intake = orders.intake
        session.settings.smart = orders.smart
        session.settings.lead = orders.lead
        session.settings.fast = orders.voice
        session.settings.language = orders.language
        session.persona = orders.persona
        session.agent_key = orders.agent_key
        session.settings.voice = agent_voices.voice_for(
            orders.agent_key
        )  # sounds like its character
        if session.muted:
            self.speech.barge_in()

    def on_audio(self, speaker_id: str, pcm: bytes, sample_rate: int, channels: int = 1) -> None:
        """One frame of one person's voice. Frames of the agent itself are ignored."""
        if not speaker_id or speaker_id == self.user_id:
            return
        self.joined(speaker_id)
        self.frames[speaker_id] = self.frames.get(speaker_id, 0) + 1
        self.seen[speaker_id] = self.clock()
        frame = room_speech.resample(mono(pcm, channels), sample_rate, self.cutter.sample_rate)
        if not frame:
            return
        self.cutter.guard = self.speech.speaking  # pi's own echo is not a person
        for turn in self.cutter.feed(
            speaker_id,
            frame,
            self.clock(),
            echo=self._is_echo(speaker_id, frame),
            voiced=self._voiced(speaker_id, frame),
        ):
            self._start(turn)
        self._read_ahead(speaker_id)
        self._end_hint(speaker_id)
        if self.speech.barge_ready(self.cutter.voiced_s()):
            self.speech.barge_in()  # a person is talking over pi: pi stops
        elif self.cutter.nod_ready(speaker_id) and len(self._tasks) < MAX_PENDING:
            task = asyncio.ensure_future(self.speech.nod())  # a quiet "mm-hm" while they talk
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    def tick(self) -> None:
        """Called a few times a second: a turn whose frames stopped coming is finished here."""
        for turn in self.cutter.idle(self.clock()):
            self._start(turn)
        for who in list(self.people):
            self._read_ahead(who)
            self._end_hint(who)
        if self.speech.barge_ready(self.cutter.voiced_s()):
            self.speech.barge_in()
        self._ticks += 1
        if self._ticks % 10 == 0 and len(self._tasks) < MAX_PENDING:  # every couple of seconds
            task = asyncio.ensure_future(self.speech.nudge())
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    def _voiced(self, speaker_id: str, frame: bytes) -> bool | None:
        """With the nvad upgrade: does a neural detector hear a human voice in this frame? None
        when the upgrade is off or the detector cannot run (the loudness gate then works alone)."""
        if "nvad" not in self.speech.session.settings.fast or not room_nvad.available():
            return None
        probe = self._probes.get(speaker_id)
        if probe is None:
            probe = self._probes[speaker_id] = room_nvad.VoiceProbe()
        pcm = room_speech.resample(frame, self.cutter.sample_rate, room_nvad.RATE)
        return probe.push(pcm)

    def _is_echo(self, speaker_id: str, frame: bytes) -> bool:
        """With the echo upgrade: is this frame pi's own voice coming back through the person's
        microphone? Judged once per 20 ms window and only while pi's voice could still be coming."""
        if "echo" not in self.speech.session.settings.fast:
            return False
        now = self.clock()
        self.echo.note_input(speaker_id, frame, self.cutter.sample_rate, now)
        window = round(now / room_echo.WINDOW_S)
        seen = self._echo_seen.get(speaker_id)
        if seen is None or seen[0] != window:
            seen = (window, self.echo.is_echo(speaker_id, now))
            self._echo_seen[speaker_id] = seen
        return seen[1]

    def _read_ahead(self, speaker_id: str) -> None:
        """A person paused long enough that their turn may be over: start reading it now, so the
        words are ready when the pause really ends (the stream upgrade; a no-op without it)."""
        if "stream" not in self.speech.session.settings.fast:
            return
        early = self.cutter.spec_snapshot(speaker_id, self.clock())
        if early is not None:
            self.speech.prehear(early)

    def _end_hint(self, speaker_id: str) -> None:
        """With the smart_turn upgrade: a person paused, so a model that listens to the end of their
        speech says whether it sounds finished, and the pause that ends the turn is moved a little
        (shorter after a complete phrase, longer in the middle of a thought). A hint only; the
        turn is still cut by the cutter, and a model that cannot run changes nothing."""
        if "smart_turn" not in self.speech.session.settings.fast or len(self._tasks) >= MAX_PENDING:
            return
        early = self.cutter.hint_snapshot(speaker_id, self.clock())
        if early is None:
            return
        task = asyncio.ensure_future(self._read_end(early))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _read_end(self, early: Turn) -> None:
        try:
            pcm = room_speech.resample(early.pcm, early.sample_rate, room_smart_turn.RATE)
            probability = await asyncio.to_thread(room_smart_turn.complete_probability, pcm)
            if probability is None:
                return
            seconds = room_smart_turn.end_silence_for(probability, room_vad.END_SILENCE_S)
            self.cutter.set_end_silence(early.speaker_id, seconds)
            logger.info("room_end_hint finished=%.2f pause=%.1f", probability, seconds)
        except Exception:  # noqa: BLE001 - a hint must never stop the agent
            logger.exception("room_end_hint_failed")

    def report(self) -> dict[str, int]:
        """How many frames each person sent since the last report (counts only, no sound)."""
        out, self.frames = self.frames, {}
        return out

    def _start(self, turn: Turn) -> None:
        if len(self._tasks) >= MAX_PENDING:
            self.dropped += 1
            return
        task = asyncio.ensure_future(self._handle(turn))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _handle(self, turn: Turn) -> None:
        try:
            reason = await self.speech.on_turn(turn)
            # why pi spoke or not, and how many people it counts: never the words
            logger.info("room_turn reason=%s customers=%d", reason, self.customers())
        except Exception:  # noqa: BLE001 - one bad turn must not stop the agent
            logger.exception("room_agent_turn_failed")

    async def drain(self) -> None:
        """Wait for the turns in flight (when leaving the room, and in tests)."""
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
