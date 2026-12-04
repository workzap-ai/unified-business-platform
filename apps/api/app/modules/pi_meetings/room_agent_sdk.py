"""The room agent's process: join the call, hear people, play pi's voice, and renew the claim.

This is the only module that imports the video provider's Python SDK (`getstream[webrtc]`, a
Linux-only native wheel in the separate `room-agent` dependency group). Everything it decides lives
in `room_agent`, `room_speech`, `room_turns` and `voice`, which are tested without the SDK. The SDK
calls below follow the SDK's source (getstream 8.2.0, getstream-rtc 0.1.0) and the Phase 0 join
test; they have NOT yet been run against a live call from this code
(see docs/pi-saas/pi-room-agent.md).

The process polls for rooms (`room_agent_claim.claim`), takes at most `MAX_ROOMS`, and for each one:
joins as `pi_agent`, publishes an audio track, feeds every person's frames to `RoomRun`, and every
`BEAT_S` seconds renews its claim and applies the host's orders. When the claim is lost, the room
ends, speech is switched off or the pause switch is on, it leaves. No audio is stored here; the only
text it writes is pi's own lines, into the meeting's transcript.
"""

import asyncio
import contextlib
import logging
import os
import secrets
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.ai.manager import build_llm_manager
from app.ai.types import Message
from app.core.config import Settings, get_settings
from app.core.database import create_engine
from app.integrations.runtime import outbound_client
from app.modules.pi import links
from app.modules.pi_meetings import (
    agent_voices,
    roman_urdu,
    room_live_wire,
    room_present_agent,
    room_recall,
    room_sight,
    room_watchdog,
    voice,
)
from app.modules.pi_meetings import room_agent_claim as claims
from app.modules.pi_meetings import room_agent_lines as lines
from app.modules.pi_meetings import room_agent_memory as memory
from app.modules.pi_meetings import room_screen_research as screen_research
from app.modules.pi_meetings.room_agent import AGENT_USER, RoomRun
from app.modules.pi_meetings.room_provider import CALL_TYPE, StreamProvider
from app.modules.pi_meetings.room_screen_research import Research
from app.modules.pi_meetings.room_sight import Beacon, Sight
from app.modules.pi_meetings.room_speech import RoomSpeech, Session
from app.modules.pi_meetings.room_speech import Settings as SpeechSettings
from app.shared import error_tracking

logger = logging.getLogger("pi_room_agent")

MAX_ROOMS = 3  # rooms one agent process holds at once
POLL_S = 5.0
WATCH_EVERY = (
    12  # polls between looks at whether the worker is writing transcripts (about a minute)
)
SEE_SCREEN_ENV = "PI_ROOM_SEE_SCREEN"  # "1" lets pi look at a shared screen; off by default
SCREEN_NOTE = "[On screen] "
_background: set[asyncio.Task[None]] = set()  # research tasks kept alive until they finish


def _research(settings: Settings, manager: Any, scope: Any) -> Research:
    """Reads the home page of a public site seen on a shared screen (outbound client: private and
    internal addresses refused) and has a fast model say what it is and its main features."""
    outbound = outbound_client(settings, httpx.AsyncClient(timeout=10, follow_redirects=False))

    async def fetch(url: str) -> dict[str, Any] | None:
        site = urlsplit(url).hostname or ""
        # redirects stay on the same registered domain (rule-auditor: a hop could go anywhere)
        return await asyncio.wait_for(links._page(outbound, url, same_site=site), 15)

    async def summarise(site: str, text: str) -> str:
        response = await manager.complete(
            scope,
            alias="fast",
            purpose="pi_room_screen_research",
            messages=[
                Message.system(screen_research.SYSTEM),
                Message.user(f"Home page of {site}:\n{text[:6000]}"),
            ],
            max_tokens=250,
        )
        return str(response.text or "")

    return Research(fetch, summarise)


MEMORY_EVERY = 12  # beats between reads of the customer's memory (about a minute)


def join_options(see_screen: bool) -> dict[str, Any]:
    """Extra arguments for joining: with sight on, the agent also receives shared screens (never
    cameras). Without it the join is exactly as before."""
    if not see_screen:
        return {}
    from getstream.video.rtc import SubscriptionConfig
    from getstream.video.rtc.pb.stream.video.sfu.models import models_pb2
    from getstream.video.rtc.tracks import TrackSubscriptionConfig

    rule = TrackSubscriptionConfig(
        track_types=[models_pb2.TRACK_TYPE_AUDIO, models_pb2.TRACK_TYPE_SCREEN_SHARE]
    )
    return {"subscription_config": SubscriptionConfig(default=rule)}


def _shown_name(event: Any) -> str:
    """The name a participant joined with (the join page asks for it), or ''."""
    for holder in (event, getattr(event, "participant", None)):
        value = getattr(holder, "name", None)
        if isinstance(value, str) and value.strip():
            return value.strip()[:60]
    return ""


def name_lookup(names: dict[str, str]) -> Any:
    """`RoomSpeech.name_of`: the name for a user id, or, for '' , the one guest's name when there
    is exactly one."""

    def name_of(uid: str) -> str:
        if uid:
            return names.get(uid, "")
        return next(iter(names.values())) if len(names) == 1 else ""

    return name_of


def _uid(event: Any) -> str:
    """The user id of a participant or of a join/leave event (the event wraps the participant)."""
    for holder in (event, getattr(event, "participant", None)):
        value = getattr(holder, "user_id", None)
        if value:
            return str(value)
    return ""


class TrackOut:
    """`room_speech.AudioOut` over the SDK's audio track."""

    def __init__(self, track: Any, pcm_data: Any, audio_format: Any) -> None:
        self.track = track
        self._pcm_data = pcm_data
        self._format = audio_format

    async def write(self, pcm: bytes, sample_rate: int) -> None:
        import numpy as np

        await self.track.write(
            self._pcm_data(
                sample_rate=sample_rate,
                format=self._format.S16,
                samples=np.frombuffer(pcm, dtype=np.int16),
                channels=1,
            )
        )

    async def flush(self) -> None:
        await self.track.flush()


async def run_room(
    settings: Settings,
    sessions: async_sessionmaker[Any],
    manager: Any,
    agent_id: str,
    room_id: Any,
    orders: claims.Orders,
) -> None:
    """Hold one room until it should be left. Never raises: a room that fails is released."""
    from getstream import AsyncStream
    from getstream.video import rtc
    from getstream.video.rtc.audio_track import AudioStreamTrack
    from getstream.video.rtc.track_util import AudioFormat, PcmData

    secret = settings.stream_api_secret
    if not settings.stream_api_key or secret is None:
        logger.error("stream_keys_missing")
        return
    client = AsyncStream(api_key=settings.stream_api_key, api_secret=secret.get_secret_value())
    track = AudioStreamTrack(sample_rate=48000, channels=1, pace=False)

    known: dict[str, Any] = {"block": {}}
    # captions with translation and the staff copilot (None unless the workspace turned one on)
    feed = room_live_wire.build_feed(orders, sessions, manager, lambda: known["block"])

    async def on_line(who: str, words: str) -> None:
        """pi's own lines go into the transcript; people's come later, from the recordings. Every
        line also goes to the live view, which never gets in the way of the call."""
        if feed is not None:
            try:
                if not lines.is_pi(who):  # pi's own lines reach it as subtitles when it starts
                    await feed.heard(who, words)
            except Exception:  # noqa: BLE001
                logger.warning("room_live_line_failed")
        if not lines.is_pi(who):
            return
        try:
            async with sessions() as db:
                (written,) = await roman_urdu.to_roman(manager, orders.scope, [words])
                if await lines.store_pi_line(db, orders, written):
                    await db.commit()
        except Exception:  # noqa: BLE001 - a missing line must never stop pi talking
            logger.warning("room_pi_line_not_stored")

    async def refresh_memory() -> None:
        """The customer's memory, read again every minute: staff may link the customer mid-call."""
        try:
            async with sessions() as db:
                known["block"] = await memory.load_block(db, orders)
        except Exception:  # noqa: BLE001 - no memory means pi asks, it never stops pi talking
            logger.warning("room_memory_not_loaded")

    await refresh_memory()

    async def on_state(session: Session) -> None:
        """Keep what pi has done, so a restarted agent carries on and does not start over."""
        when = (
            datetime.now(UTC) - timedelta(seconds=time.monotonic() - session.last_spoke_at)
            if session.last_spoke_at is not None
            else None
        )
        async with sessions() as db:
            if await claims.save_state(
                db,
                room_id,
                agent_id,
                spoken=session.spoken,
                disclosed=session.disclosed,
                halted=session.halted,
                last_spoke_at=when,
                notes=room_recall.pack(session),
            ):
                await db.commit()

    # what pi did before a restart: the pause since it last spoke is counted on this clock
    since = (
        (datetime.now(UTC) - orders.last_spoke_at).total_seconds()
        if orders.last_spoke_at is not None
        else None
    )
    out = TrackOut(track, PcmData, AudioFormat)
    see_screen = os.environ.get(SEE_SCREEN_ENV, "") == "1"

    async def on_screen_note(note: str) -> None:
        await on_line(voice.PI_LABEL, SCREEN_NOTE + note)

    http = httpx.AsyncClient()
    research = _research(settings, manager, orders.scope)

    async def on_screen_site(site: str) -> None:
        """A public site or product is on the shared screen: pi reads up on it in the
        background (the look loop never waits for it). What it learned stays with pi for this
        call only: it is never written into the transcript as something pi said, so no summary
        or memory extractor lifts unchecked web text (rule-auditor, 2026-11-30)."""

        async def learn() -> None:
            about = await research.learn(site)
            logger.info("room_screen_research learned=%s chars=%d", bool(about), len(about))

        task = asyncio.create_task(learn())
        _background.add(task)
        task.add_done_callback(_background.discard)

    sight = Sight(
        manager,
        orders.scope,
        clock=time.monotonic,
        on_note=on_screen_note,
        on_site=on_screen_site,
    )
    provider = StreamProvider(http, settings.stream_api_key, secret.get_secret_value())

    async def send_state(state: str, agent: str, phase: str = "listening") -> None:
        await provider.set_state(
            orders.call_id, {"pi_screen": state, "pi_agent": agent, "pi_phase": phase}
        )

    beacon = Beacon(
        sight,
        send_state,
        clock=time.monotonic,
        agent=lambda: speech.session.agent_key,
        phase=lambda: speech.phase,
    )

    async def on_phase(_phase: str) -> None:
        """pi's state changed (listening, thinking, speaking): the room is told at once."""
        await beacon.tick()

    speech = RoomSpeech(
        manager=manager,
        scope=orders.scope,
        session=Session(
            SpeechSettings(
                mode="speak" if orders.speak else "off",
                intake=orders.intake,
                language=orders.language,
                voice=agent_voices.voice_for(orders.agent_key),
            ),
            agent_key=orders.agent_key,
            disclosed=orders.disclosed,
            # the disclosure was spoken before the restart: the rules must know it was made
            history=[voice.Said(True, voice.opening(language=orders.language))]
            if orders.disclosed
            else [],
            halted=orders.halted,
            spoken=orders.spoken,
            last_spoke_at=None if since is None else time.monotonic() - max(0.0, since),
        ),
        out=out,
        customers=lambda: 0,
        someone_speaking=lambda: False,
        clock=time.monotonic,
        on_line=on_line,
        on_state=on_state,
        on_say=feed.said if feed is not None else None,  # the subtitle starts with the voice
        on_phase=on_phase,
        what_i_know=lambda: known["block"],
        on_screen=sight.current,
    )
    room_recall.restore(speech.session, orders.notes)  # what pi noted before a restart
    speech.pace = True  # real time: pi is 'speaking' for as long as it is heard
    speech.can_see_screen = see_screen
    speech.screen = lambda: (sight.sharing, sight.current())
    speech.look_now = sight.ask
    speech.screen_about = lambda: research.about(sight.current_site())
    speech.screen_site = lambda: screen_research.public_site(sight.current_site())
    names: dict[str, str] = {}  # guest user id -> the name they joined with (this call only)
    speech.name_of = name_lookup(names)
    run = RoomRun(speech, clock=time.monotonic)
    run.apply(orders)
    stop = asyncio.Event()

    def on_audio(pcm: Any) -> None:
        participant = getattr(pcm, "participant", None)
        who = str(getattr(participant, "user_id", "") or "")
        data = pcm.to_int16()
        run.on_audio(who, data.to_bytes(), int(data.sample_rate), int(data.channels or 1))

    async def watch_screen(remote: Any) -> None:
        """Looks at a shared screen now and then; ends when the share ends. Never raises."""
        begun = False
        try:
            async for frame in remote.video_frames():
                if not room_sight.looks_like_screen(frame.width, frame.height):
                    # a small picture is a camera: pi does not look at people, and a camera is
                    # not a shared screen
                    logger.info("room_video_skipped frame=%dx%d", frame.width, frame.height)
                    return
                if not begun:
                    begun = True
                    sight.begin()
                    logger.info("room_screen_shared frame=%dx%d", frame.width, frame.height)
                note = await sight.look(frame.data, frame.width, frame.height)
                if note or sight.looks:  # sizes and counts only, never what was seen
                    logger.info(
                        "room_screen_look looks=%d note_chars=%d frame=%dx%d",
                        sight.looks,
                        len(note),
                        frame.width,
                        frame.height,
                    )
                if stop.is_set():
                    return
                # the stream keeps only the newest frame while this waits
                await asyncio.sleep(room_sight.EVERY_S)
        except Exception:  # noqa: BLE001 - sight is a bonus
            logger.warning("room_screen_watch_ended")
        finally:
            if begun:
                sight.end()
            logger.info("room_screen_stopped")

    screen_tasks: set[asyncio.Task[None]] = set()

    def on_track(remote: Any) -> None:
        kind = getattr(remote, "track_type", None)
        # which kinds of track reach the agent, with no names: tells 'not received' from 'not read'
        published = [
            room_sight.track_kind(t)
            for t in getattr(getattr(remote, "participant", None), "published_tracks", []) or []
        ]
        logger.info(
            "room_track kind=%s published=%s see_screen=%s",
            room_sight.track_kind(kind),
            published,
            see_screen,
        )
        if not see_screen:
            return
        if not room_sight.is_shared_screen(kind):
            return  # audio: not looked at
        task = asyncio.create_task(watch_screen(remote))
        screen_tasks.add(task)
        task.add_done_callback(screen_tasks.discard)

    presenter_box: dict[str, Any] = {"presenter": None}  # made once the agent is in the call

    async def beat_loop() -> None:
        unread_since: float | None = None
        beats = 0
        while not stop.is_set():
            await asyncio.sleep(claims.BEAT_S)
            beats += 1
            if beats % MEMORY_EVERY == 0:
                await refresh_memory()
            try:
                async with sessions() as db:
                    got = await claims.beat(db, room_id, agent_id, datetime.now(UTC))
                    await db.commit()
                unread_since = None
            except Exception:  # noqa: BLE001 - a database blip must not drop pi at once
                logger.warning("room_beat_failed")
                run.speech.session.muted = True  # fail closed: no orders means no speaking
                run.speech.barge_in()
                unread_since = unread_since or time.monotonic()
                if time.monotonic() - unread_since > claims.LEASE_S:
                    stop.set()
                continue
            if got is None or not got.stay:
                stop.set()
                return
            run.apply(got)
            presenter = presenter_box["presenter"]
            if presenter is not None:  # a slide on show follows what the room says
                await presenter.apply(got.present)

    async def tick_loop() -> None:
        """Ends turns by the clock when frames stop, and says how much audio is arriving."""
        ticks = 0
        while not stop.is_set():
            await asyncio.sleep(0.2)
            run.tick()
            ticks += 1
            if ticks % 10 == 0:  # every 2 seconds: tell the room whether pi has the screen
                await beacon.tick()
            if ticks % 50 == 0:  # every 10 seconds
                heard = run.report()
                if heard:
                    logger.info(
                        "room_audio frames=%s peak=%s threshold=%s speaking=%s",
                        heard,
                        run.cutter.peaks(),
                        int(run.cutter.loud_rms),
                        run.cutter.speaking(),
                    )

    beat_task: asyncio.Task[None] | None = None
    tick_task: asyncio.Task[None] | None = None
    try:
        call = client.video.call(CALL_TYPE, orders.call_id)
        async with await rtc.join(call, AGENT_USER, **join_options(see_screen)) as connection:
            connection.on("audio", on_audio)

            def joined(p: Any) -> None:
                uid = _uid(p)
                if uid.startswith("g_") and (shown := _shown_name(p)):
                    names[uid] = shown  # kept in this process only, to greet them
                run.joined(uid)

            def left(p: Any) -> None:
                names.pop(_uid(p), None)
                run.left(_uid(p))

            connection.on("participant_joined", joined)
            connection.on("participant_left", left)
            connection.on("call_ended", lambda *_: stop.set())
            connection.on("track_added", on_track)
            await connection.add_tracks(audio=track)
            presenter_box["presenter"] = room_present_agent.Presenter(connection)
            await presenter_box["presenter"].apply(orders.present)  # a restart mid-presentation
            for person in connection.participants_state.get_participants():
                joined(person)
            beat_task = asyncio.create_task(beat_loop())
            tick_task = asyncio.create_task(tick_loop())
            await stop.wait()
            await run.drain()
    except Exception:  # noqa: BLE001 - the room is released below so another agent can try
        logger.exception("room_agent_failed")
    finally:
        stop.set()
        if presenter_box["presenter"] is not None:
            with contextlib.suppress(Exception):
                await presenter_box["presenter"].stop()
        if feed is not None:  # the last translations and tips still in flight
            with contextlib.suppress(Exception):
                await asyncio.wait_for(feed.settle(), 5)
        for task in (beat_task, tick_task):
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
        with contextlib.suppress(Exception):
            async with sessions() as db:
                await claims.release(db, room_id, agent_id)
                await db.commit()
        with contextlib.suppress(Exception):
            await provider.set_state(orders.call_id, {"pi_screen": "none"})
        with contextlib.suppress(Exception):
            await http.aclose()
        with contextlib.suppress(Exception):
            await client.aclose()


async def main() -> None:
    """The agent service: claim rooms, hold them, repeat. One process, a few rooms."""
    settings = get_settings()
    logging.basicConfig(level=logging.INFO)
    error_tracking.init("pi-room-agent")  # off unless SENTRY_DSN is set; types only
    engine = create_engine(settings)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    http = httpx.AsyncClient(timeout=15, follow_redirects=False)
    manager = build_llm_manager(settings, http, sessions)
    agent_id = f"agent-{secrets.token_hex(8)}"
    held: dict[Any, asyncio.Task[None]] = {}
    logger.info("room_agent_started %s", agent_id)
    polls = 0
    try:
        while True:
            polls += 1
            if polls % WATCH_EVERY == 0:  # the worker cannot report its own death: this does
                async with sessions() as db:
                    await room_watchdog.transcripts_stuck(db)
            for room_id, task in list(held.items()):
                if task.done():
                    held.pop(room_id)
            if len(held) < MAX_ROOMS:
                try:
                    async with sessions() as db:
                        taken = await claims.claim(
                            db, agent_id, datetime.now(UTC), limit=MAX_ROOMS - len(held)
                        )
                        found = []
                        for room in taken:
                            orders = await claims.beat(db, room.id, agent_id, datetime.now(UTC))
                            if orders is not None and orders.stay:
                                found.append((room.id, orders))
                        await db.commit()
                    for room_id, orders in found:
                        if room_id not in held:
                            held[room_id] = asyncio.create_task(
                                run_room(settings, sessions, manager, agent_id, room_id, orders)
                            )
                except Exception:  # noqa: BLE001 - keep polling
                    logger.exception("room_claim_failed")
            await asyncio.sleep(POLL_S)
    finally:
        for task in held.values():
            task.cancel()
        await http.aclose()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
