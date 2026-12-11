import logging
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
from arq import cron
from arq.connections import RedisSettings
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.ai.spend_watch import sweep_ai_spend
from app.core.config import get_settings
from app.core.database import create_engine
from app.core.logging import configure_logging
from app.integrations.jobs import JOBS as INTEGRATION_JOBS
from app.integrations.jobs import integrations_sweep
from app.modules.pi.check_in import sweep_check_ins
from app.modules.pi.evalkit.history import sweep as sweep_evaluations
from app.modules.pi.followups import sweep_followups
from app.modules.pi.knowledge_jobs import index_document, sweep_knowledge
from app.modules.pi.live_events import heartbeat as events_heartbeat
from app.modules.pi.research_watch import sweep as sweep_research_watch
from app.modules.pi.runtime import process_pi_event, send_pi_message, sweep_pi
from app.modules.pi.semantic import embed_document
from app.modules.pi.session_snapshot import sweep_session_snapshots
from app.modules.pi_customer.engine import sweep_customer_journeys
from app.modules.pi_meetings.room_jobs import finish_meeting_room, sweep_meeting_rooms
from app.modules.pi_saas.calendar_sync import JOBS as PI_CALENDAR_JOBS
from app.modules.pi_saas.calendar_sync import sweep_pi_calendar
from app.modules.pi_saas.campaigns import sweep_campaigns
from app.modules.pi_saas.digests import sweep_digests
from app.modules.pi_saas.drift_run import drift_check_daily as pi_drift_check
from app.modules.pi_saas.health import heal as pi_health_heal
from app.modules.pi_saas.health_selftest import self_test_daily as pi_health_self_test
from app.modules.pi_saas.jobs import JOBS as PI_SAAS_JOBS
from app.modules.pi_saas.jobs import sweep_pi_saas
from app.modules.pi_saas.meeting_board import remind_upcoming as remind_meetings
from app.modules.pi_saas.team_alerts import remind_due as remind_team_due
from app.modules.pi_saas.team_alerts import send_team_alert
from app.modules.pi_saas.team_board import sweep as sweep_team_board
from app.modules.pi_saas.template_sends import sweep_template_sends
from app.shared import error_tracking


async def health_probe(ctx: dict[str, Any]) -> str:
    """Side-effect-free job for deployment smoke checks; never tenant business work."""
    return "ok"


JOB_FUNCTIONS: dict[str, Callable[..., Awaitable[Any]]] = {
    "health_probe": health_probe,
    "process_pi_event": process_pi_event,
    "sweep_pi_campaigns": sweep_campaigns,
    "sweep_template_sends": sweep_template_sends,
    "sweep_pi_digests": sweep_digests,
    "send_pi_message": send_pi_message,
    "sweep_pi": sweep_pi,
    "sweep_followups": sweep_followups,
    "sweep_check_ins": sweep_check_ins,
    "sweep_session_snapshots": sweep_session_snapshots,
    "sweep_customer_journeys": sweep_customer_journeys,
    "embed_document": embed_document,
    "index_document": index_document,
    "sweep_knowledge": sweep_knowledge,
    # video rooms: write the transcript of a finished call from its audio (Urdu and others)
    "sweep_meeting_rooms": sweep_meeting_rooms,
    # a daily look at AI usage per workspace: an alert when it looks high, never a block
    "sweep_ai_spend": sweep_ai_spend,
    "finish_meeting_room": finish_meeting_room,
    # pi Health: safe self-fixes (every 5 minutes) and daily self-tests.
    "pi_health_heal": pi_health_heal,
    "pi_health_self_test": pi_health_self_test,
    "pi_drift_check": pi_drift_check,
    "pi_research_watch": sweep_research_watch,
    # Stored evaluation numbers of the free, deterministic suites (daily, no model call).
    "pi_evaluations": sweep_evaluations,
    # Team board: the team's real work becomes cards (every 2 minutes).
    "sweep_team_board": sweep_team_board,
    # Team alerts on WhatsApp: a card given to someone; cards due within the hour.
    "send_team_alert": send_team_alert,
    "remind_team_due": remind_team_due,
    "remind_meetings": remind_meetings,
    # Integration platform: inbound events, outbox dispatch, deliveries, sync, sweep.
    **INTEGRATION_JOBS,
    # Pi SaaS: provider/billing webhooks and lifecycle sweep.
    **PI_SAAS_JOBS,
    # Booking -> Google Calendar event sync (after commit, idempotent).
    **PI_CALENDAR_JOBS,
}


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    # The API configures this in its lifespan; without it here the worker's platform logs (the
    # per-turn "pi turn timing" line among them) were never written as JSON.
    configure_logging(settings.log_level)
    error_tracking.init("pi-worker")  # off unless SENTRY_DSN is set; exception types only
    ctx["settings"] = settings
    ctx["engine"] = create_engine(settings)
    ctx["sessions"] = async_sessionmaker(ctx["engine"], expire_on_commit=False)
    ctx["http"] = httpx.AsyncClient(timeout=15, follow_redirects=False)
    await on_job_start(ctx, force=True)


async def on_job_start(ctx: dict[str, Any], *, force: bool = False) -> None:
    """Keep operator-saved platform keys current (checked at most every 15 seconds)."""
    from app.modules.pi_saas import platform_config

    try:
        async with ctx["sessions"]() as session:
            if force:
                await platform_config.apply(session, ctx["settings"])
            else:
                await platform_config.refresh(session, ctx["settings"])
    except Exception:  # noqa: BLE001 - .env values keep working
        logging.getLogger("platform").warning("platform_config_load_failed")


async def shutdown(ctx: dict[str, Any]) -> None:
    await ctx["http"].aclose()
    await ctx["engine"].dispose()


class WorkerSettings:
    functions = list(JOB_FUNCTIONS.values())
    on_startup = startup
    on_shutdown = shutdown
    on_job_start = on_job_start
    cron_jobs = [
        cron(sweep_pi, second={0, 30}, unique=True),
        cron(events_heartbeat, second={5, 35, 55}, unique=True),
        cron(sweep_followups, minute=set(range(0, 60, 5)), second=10, unique=True),
        cron(sweep_check_ins, minute=set(range(2, 60, 5)), second=30, unique=True),
        cron(sweep_session_snapshots, minute=set(range(4, 60, 5)), second=40, unique=True),
        cron(sweep_customer_journeys, second={50}, unique=True),
        cron(sweep_knowledge, second={20, 50}, unique=True),
        cron(sweep_meeting_rooms, second={12, 42}, unique=True),
        cron(sweep_ai_spend, minute={17, 47}, second=20, unique=True),
        cron(integrations_sweep, second={15}, unique=True),
        cron(sweep_pi_saas, second={40}, unique=True),
        cron(sweep_pi_calendar, second={5, 35}, unique=True),
        cron(sweep_campaigns, second={25, 55}, unique=True),
        cron(sweep_template_sends, second={10, 40}, unique=True),
        cron(sweep_digests, minute={7, 37}, second=45, unique=True),
        cron(pi_health_heal, minute=set(range(3, 60, 5)), second=15, unique=True),
        cron(pi_health_self_test, minute={23}, second=0, unique=True),
        cron(pi_drift_check, hour={3}, minute={41}, second=0, unique=True),
        cron(sweep_research_watch, hour={4}, minute={11}, second=0, unique=True),
        cron(sweep_evaluations, hour={4}, minute={31}, second=0, unique=True),
        cron(sweep_team_board, minute=set(range(1, 60, 2)), second=25, unique=True),
        cron(remind_team_due, minute={6, 21, 36, 51}, second=35, unique=True),
        cron(remind_meetings, minute=set(range(1, 60, 5)), second=45, unique=True),
    ]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url.get_secret_value())
    queue_name = get_settings().job_queue_name
    max_jobs = 10
    job_timeout = 180
    max_tries = 3
    keep_result = 60
    health_check_interval = 15
