"""Cuts each person's live audio into spoken turns, so pi can hear one finished turn at a time.

The room agent receives raw audio frames per person (the provider's captions cannot be trusted for
Urdu). This is the plain energy gate that turns those frames into turns: a turn starts when the
voice has been loud for a moment, ends after a short silence, is cut at a maximum length, and a
blip that is too short to be speech is dropped. No audio leaves this object except a finished turn,
which the caller transcribes and then drops: nothing here stores audio.

Pure Python on 16-bit mono PCM (no numpy), so it is unit-tested without the provider's SDK.
"""

import math
from array import array
from dataclasses import dataclass, field

LOUD_RMS = 450  # 16-bit samples; a quiet room is below this, a speaking voice above it
MIN_LOUD_RMS = 170  # a quiet microphone in a quiet room: never listen below this
FLOOR_FACTOR = 4.0  # speech must be this many times louder than the room's own noise
FLOOR_LEARN_S = 0.6  # quiet heard before the room's noise level is trusted
LEARN_CEIL = 120  # only frames this quiet are room noise: a soft voice is never learned as noise
START_S = 0.12  # the voice must stay loud this long to start a turn
# a pause this long ends the turn. 0.65 cut people mid-thought into dozens of fragments (59 turns in
# 11 minutes, live test 16); a little longer gives pi whole sentences and still answers quickly
END_SILENCE_S = 0.9
MIN_TURN_S = 0.5  # a shorter turn is a cough or a click: dropped
MAX_TURN_S = 15.0  # a longer turn is cut here and a new one starts
NOD_AFTER_S = 5.0  # a person who has talked this long without a break may get a small "mm-hm"
NOD_PAUSE_S = 0.3  # ...in a breath between words (a pause this long, shorter than a turn's end)
PRE_ROLL_S = 0.25  # audio kept from just before the voice started, so no word is clipped
SPEC_AFTER_S = 0.45  # a pause this long may be the end of the turn: reading it can start now
SPEC_MIN_S = 2.0  # ...but only for a turn with at least this much voice (short ones are cheap)
HINT_AFTER_S = 0.3  # a pause this long: the model is asked now (it needs ~0.2 s on one CPU thread)
HINT_MIN_S = 0.8  # a turn needs this much voice before a second opinion on its end is asked
END_MIN_S = 0.6  # a hint can shorten the turn-end pause to this at the least (0.65 cut people)
END_MAX_S = 1.4  # ...and lengthen it to this at the most


@dataclass(frozen=True)
class Turn:
    speaker_id: str
    pcm: bytes  # 16-bit little-endian mono
    sample_rate: int
    started_at: float  # seconds on the caller's clock
    ended_at: float
    # the loudest frame of the turn (0 when unknown): a turn that never rose above room noise
    # is not worth sending to speech-to-text, which writes sentences out of noise
    peak: float = 0.0


def rms(frame: bytes) -> float:
    samples = array("h")
    samples.frombytes(frame[: len(frame) - len(frame) % 2])
    if not samples:
        return 0.0
    return math.sqrt(sum(s * s for s in samples) / len(samples))


@dataclass
class _Person:
    pre: list[tuple[bytes, float]] = field(default_factory=list)  # recent quiet frames
    pre_s: float = 0.0
    loud_s: float = 0.0  # consecutive loud time before a turn has started
    held: list[bytes] = field(default_factory=list)  # the loud frames while it is deciding
    frames: list[bytes] = field(default_factory=list)  # the turn in progress
    quiet_s: float = 0.0
    length_s: float = 0.0
    voiced_s: float = 0.0  # time of loud (voiced) frames in this turn: pauses are not counted
    started_at: float = 0.0
    speaking: bool = False
    last_at: float = 0.0  # when the last frame came
    nod_at_s: float = 0.0  # how far into this turn the last nod was
    turn_peak: float = 0.0  # loudest frame of the turn in progress
    peak: float = 0.0  # loudest frame since the last report (a level, never any sound)
    floor: float = 0.0  # this person's background noise level, learned from quiet frames
    floor_s: float = 0.0  # seconds of quiet heard so far
    spec_done: bool = False  # this turn already had its early reading (at most one per turn)
    end_silence: float = END_SILENCE_S  # the pause that ends this turn (a hint may move it)
    hint_done: bool = False  # this pause already had its end-of-turn reading


class TurnCutter:
    """Feed it frames; it returns the turns that have just ended."""

    def __init__(self, sample_rate: int = 48000, loud_rms: float = LOUD_RMS) -> None:
        self.sample_rate = sample_rate
        self.loud_rms = loud_rms
        self._people: dict[str, _Person] = {}
        # True while pi itself is speaking: the room's own echo of pi must not count as a
        # person, so the default (higher) threshold applies, not the adapted one
        self.guard = False

    def speaking(self) -> bool:
        """True while anyone is in the middle of a turn (pi must not talk over them)."""
        return any(p.speaking for p in self._people.values())

    def talking_s(self) -> float:
        """How long the longest current turn has lasted, in seconds (0 when nobody is talking)."""
        return max((p.length_s for p in self._people.values() if p.speaking), default=0.0)

    def voiced_s(self) -> float:
        """How much actual voice the most-voiced current turn holds, in seconds. Unlike
        `talking_s` it does not count the pauses inside a turn, so a person who pauses a lot is
        not mistaken for someone talking over pi (barge-in uses this one)."""
        return max((p.voiced_s for p in self._people.values() if p.speaking), default=0.0)

    def is_speaking(self, speaker_id: str) -> bool:
        """True while this one person is in the middle of a turn."""
        person = self._people.get(speaker_id)
        return bool(person and person.speaking)

    def nod_ready(self, speaker_id: str) -> bool:
        """True once per stretch of long speech, in a small pause: a listener's "mm-hm" fits
        here. It only says the moment is right; the caller decides whether pi nods at all."""
        person = self._people.get(speaker_id)
        if (
            person is None
            or not person.speaking
            or person.length_s - person.nod_at_s < NOD_AFTER_S
            or not NOD_PAUSE_S <= person.quiet_s < person.end_silence
        ):
            return False
        person.nod_at_s = person.length_s
        return True

    def spec_snapshot(self, speaker_id: str, at: float) -> Turn | None:
        """The turn as it is so far, once, when its speaker has paused long enough that the turn
        may be over. The caller may start reading it early; the turn is NOT finished (a person who
        goes on makes the early reading useless, and it is dropped by the caller)."""
        person = self._people.get(speaker_id)
        if (
            person is None
            or not person.speaking
            or person.spec_done
            or person.quiet_s < SPEC_AFTER_S
            or person.length_s - person.quiet_s < SPEC_MIN_S
        ):
            return None
        person.spec_done = True
        return Turn(
            speaker_id=speaker_id,
            pcm=b"".join(person.frames),
            sample_rate=self.sample_rate,
            started_at=person.started_at,
            ended_at=at,
            peak=person.turn_peak,
        )

    def hint_snapshot(self, speaker_id: str, at: float) -> Turn | None:
        """The turn so far, once per pause, so a second opinion (room_smart_turn) can say whether
        it sounds finished. Like `spec_snapshot`, the turn is NOT finished and nothing is kept."""
        person = self._people.get(speaker_id)
        if (
            person is None
            or not person.speaking
            or person.hint_done
            or person.quiet_s < HINT_AFTER_S
            or person.voiced_s < HINT_MIN_S
        ):
            return None
        person.hint_done = True
        return Turn(
            speaker_id=speaker_id,
            pcm=b"".join(person.frames),
            sample_rate=self.sample_rate,
            started_at=person.started_at,
            ended_at=at,
            peak=person.turn_peak,
        )

    def set_end_silence(self, speaker_id: str, seconds: float) -> None:
        """Move the pause that ends this person's current turn. Always inside END_MIN_S..END_MAX_S
        and never before the model could have answered, so a wrong hint can only make pi a little
        quicker or a little slower, never cut a turn mid-word. It lasts until the person speaks
        again."""
        person = self._people.get(speaker_id)
        if person is not None and person.speaking and person.hint_done and person.quiet_s > 0:
            person.end_silence = min(END_MAX_S, max(END_MIN_S, HINT_AFTER_S + 0.1, seconds))

    def _threshold(self, person: _Person) -> float:
        """How loud a frame must be to count as a voice for this person. Never above the default,
        so a noisy room is no worse off; lower for a quiet microphone once its background level is
        known, so a soft speaker is still heard (found live: pi did not answer a quiet customer)."""
        if self.guard or person.floor_s < FLOOR_LEARN_S:
            return self.loud_rms
        return min(self.loud_rms, max(MIN_LOUD_RMS, person.floor * FLOOR_FACTOR))

    @staticmethod
    def _learn(person: _Person, level: float, seconds: float) -> None:
        """Track the quiet level slowly (a few seconds), so a cough or a click does not move it."""
        person.floor_s += seconds
        weight = min(0.5, seconds / 3.0)
        person.floor = (
            level if person.floor == 0.0 else person.floor + (level - person.floor) * weight
        )

    def peaks(self) -> dict[str, int]:
        """The loudest frame of each person since the last call (numbers only), to tell
        'too quiet to be heard' from 'heard but not addressed' in the logs."""
        out = {who: int(p.peak) for who, p in self._people.items() if p.peak}
        for p in self._people.values():
            p.peak = 0.0
        return out

    def forget(self, speaker_id: str) -> None:
        self._people.pop(speaker_id, None)

    def feed(
        self,
        speaker_id: str,
        frame: bytes,
        at: float,
        *,
        echo: bool = False,
        voiced: bool | None = None,
    ) -> list[Turn]:
        """One frame (16-bit mono PCM at the cutter's rate) from one person, at time `at`.
        `echo`: the caller says this frame is pi's own voice coming back: it counts as quiet and
        is not learned as the room's noise. `voiced`: a neural detector's verdict (room_nvad.py);
        False makes a loud frame count as quiet, None means there is no verdict."""
        if not speaker_id or len(frame) < 2:
            return []
        seconds = (len(frame) // 2) / self.sample_rate
        person = self._people.setdefault(speaker_id, _Person())
        person.last_at = at
        level = rms(frame)
        person.peak = max(person.peak, level)
        loud = level >= self._threshold(person) and not echo and voiced is not False
        if person.speaking or loud:
            person.turn_peak = max(person.turn_peak, level)
        if not loud and not echo and not person.speaking and level < LEARN_CEIL:
            self._learn(person, level, seconds)
        out: list[Turn] = []
        if not person.speaking:
            self._before_turn(person, frame, seconds, loud, at)
            return out
        person.frames.append(frame)
        person.length_s += seconds
        if loud:
            person.voiced_s += seconds
        person.quiet_s = 0.0 if loud else person.quiet_s + seconds
        if loud:  # they went on: the last end-of-turn hint no longer applies
            person.end_silence = END_SILENCE_S
            person.hint_done = False
        if person.quiet_s >= person.end_silence or person.length_s >= MAX_TURN_S:
            turn = self._finish(speaker_id, person, at)
            if turn is not None:
                out.append(turn)
        return out

    def idle(self, at: float) -> list[Turn]:
        """Turns that ended because the frames stopped. A browser or a server may send nothing
        while someone is silent: a turn is then finished by the clock, not by quiet frames,
        or it would never end and pi would think the person is still talking."""
        out: list[Turn] = []
        for speaker_id, person in self._people.items():
            gap = at - person.last_at
            if person.speaking and gap >= person.end_silence:
                person.quiet_s += gap
                person.length_s += gap
                turn = self._finish(speaker_id, person, at)
                if turn is not None:
                    out.append(turn)
        return out

    def flush(self, speaker_id: str, at: float) -> Turn | None:
        """The person left: whatever they were saying is a finished turn."""
        person = self._people.pop(speaker_id, None)
        if person is None or not person.speaking:
            return None
        return self._finish(speaker_id, person, at)

    def _before_turn(
        self, person: _Person, frame: bytes, seconds: float, loud: bool, at: float
    ) -> None:
        if not loud:
            person.loud_s = 0.0
            person.held.clear()
            person.pre.append((frame, seconds))
            person.pre_s += seconds
            while person.pre_s > PRE_ROLL_S and person.pre:
                person.pre_s -= person.pre.pop(0)[1]
            return
        person.held.append(frame)
        person.loud_s += seconds
        if person.loud_s >= START_S:
            person.speaking = True
            person.frames = [f for f, _ in person.pre] + person.held
            person.length_s = person.pre_s + person.loud_s
            person.voiced_s = person.loud_s
            person.started_at = at - person.length_s
            person.quiet_s = 0.0
            person.pre.clear()
            person.pre_s = 0.0
            person.held = []

    def _finish(self, speaker_id: str, person: _Person, at: float) -> Turn | None:
        voiced = person.length_s - person.quiet_s
        turn = Turn(
            speaker_id=speaker_id,
            pcm=b"".join(person.frames),
            sample_rate=self.sample_rate,
            started_at=person.started_at,
            ended_at=at,
            peak=person.turn_peak,
        )
        person.turn_peak = 0.0
        person.spec_done = False
        person.end_silence = END_SILENCE_S
        person.hint_done = False
        person.frames = []
        person.nod_at_s = 0.0
        person.speaking = False
        person.length_s = 0.0
        person.voiced_s = 0.0
        person.quiet_s = 0.0
        person.loud_s = 0.0
        return turn if voiced >= MIN_TURN_S else None
