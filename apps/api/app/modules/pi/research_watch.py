"""The scheduled research watch (opt-in `response_rules.brain.research_watch`).

Once a week, for each workspace that turned it on, pi searches a short list of topics in official
sources only and keeps what is new. Nothing is sent to anyone; the weekly digest shows the new
items with their source and date.

Design (no new table, no migration, no model call):

* Topics: `brain.watch_topics` (at most MAX_TOPICS short plain-text queries, each cleaned like a
  chat query) or STARTER_TOPICS when none are set.
* Search: the same providers, official-host filter and daily budget as chat research
  (`web_research.search`, `web_research.spend`). A topic is searched once a week. No Redis, no key
  or an exhausted budget means no search, never an error.
* What is kept is only the result's title and https address, both from the official allowlist,
  the title redacted and dropped if it reads like an instruction. No page is opened.
* Store: one JSON row per workspace in `pi_platform_state` (key `research_watch:<tenant>`):
  `last_run`, `seen` (addresses already reported, per topic, bounded) and `findings` (the newest
  MAX_FINDINGS). A finding is reported once; the same address is never reported again.
* Fetched text is data: it is shown to staff in the digest with its source, never placed in a
  prompt and never sent to a customer.
"""

import logging
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.pi import research, safety, web_research
from app.modules.pi.models import PiSettings
from app.modules.pi_saas.models import PiPlatformState
from app.shared.scope import WorkspaceScope

logger = logging.getLogger(__name__)

KEY_PREFIX = "research_watch:"
MAX_TOPICS = 5
MAX_NEW_PER_TOPIC = 3
MAX_FINDINGS = 30
MAX_SEEN = 40
TITLE_CHARS = 120
RUN_EVERY_DAYS = 7
SHOWN_IN_DIGEST = 5
STARTER_TOPICS = (
    "Shopify app store API changes",
    "WhatsApp Business Platform pricing and policy updates",
    "Meta Cloud API changelog",
    "OpenAI API deprecations and new models",
    "Anthropic Claude API release notes",
)


def enabled(response_rules: dict[str, Any] | None) -> bool:
    brain = (response_rules or {}).get("brain")
    return isinstance(brain, dict) and brain.get("research_watch") is True


def topics_of(response_rules: dict[str, Any] | None) -> list[str]:
    """The workspace's topics (cleaned, deduplicated, at most MAX_TOPICS) or the starter list."""
    brain = (response_rules or {}).get("brain")
    raw = brain.get("watch_topics") if isinstance(brain, dict) else None
    found: list[str] = []
    for item in raw if isinstance(raw, list) else []:
        query = web_research.clean_query(item)
        if query and query not in found:
            found.append(query)
    return (found or list(STARTER_TOPICS))[:MAX_TOPICS]


def key_of(tenant_id: UUID) -> str:
    return f"{KEY_PREFIX}{tenant_id}"


def clean_title(raw: Any) -> str | None:
    """A result title that is safe to show: one line, redacted, not an instruction."""
    text = " ".join(str(raw or "").split())[:TITLE_CHARS]
    text = safety.redact_pii(text).text
    if len(text) < 4 or research.injection_risk(text):
        return None
    return text


def due(state: dict[str, Any], now: datetime) -> bool:
    last = state.get("last_run")
    try:
        return last is None or date.fromisoformat(str(last)) <= (
            now.date() - timedelta(days=RUN_EVERY_DAYS)
        )
    except ValueError:
        return True


def merge(
    state: dict[str, Any], topic: str, results: list[dict[str, str]], now: datetime
) -> list[dict[str, str]]:
    """Add this topic's results to the state; return only the items not reported before."""
    seen: dict[str, list[str]] = state.setdefault("seen", {})
    known = seen.setdefault(topic, [])
    added: list[dict[str, str]] = []
    for result in results:
        url = result.get("url", "")
        title = clean_title(result.get("title"))
        if not url or title is None or url in known or len(added) >= MAX_NEW_PER_TOPIC:
            continue
        known.append(url)
        added.append(
            {
                "topic": topic,
                "title": title,
                "url": url,
                "host": research.host_of(url),
                "found": now.date().isoformat(),
            }
        )
    seen[topic] = known[-MAX_SEEN:]
    state["findings"] = (added + list(state.get("findings") or []))[:MAX_FINDINGS]
    return added


async def load(session: AsyncSession, tenant_id: UUID, *, lock: bool = False) -> dict[str, Any]:
    row = await session.get(PiPlatformState, key_of(tenant_id), with_for_update=lock)
    value = row.value if row is not None else None
    return dict(value) if isinstance(value, dict) else {}


async def save(session: AsyncSession, tenant_id: UUID, state: dict[str, Any]) -> None:
    await session.execute(
        insert(PiPlatformState)
        .values(key=key_of(tenant_id), value=state)
        .on_conflict_do_update(index_elements=["key"], set_={"value": state})
    )


async def run_workspace(
    session: AsyncSession,
    scope: WorkspaceScope,
    response_rules: dict[str, Any],
    *,
    outbound: Any,
    redis: Any,
    settings: Any,
    now: datetime | None = None,
    force: bool = False,
) -> int:
    """One weekly run for one workspace. Returns how many new findings were kept. Never raises."""
    now = now or datetime.now(UTC)
    if not enabled(response_rules) or not web_research.providers(settings):
        return 0
    try:
        state = await load(session, scope.tenant_id, lock=True)
        if not force and not due(state, now):
            return 0
        kept = 0
        for topic in topics_of(response_rules):
            if not await web_research.spend(redis, scope.tenant_id, scope.environment_id, now):
                break
            results, _provider = await web_research.search(outbound, settings, topic)
            kept += len(merge(state, topic, results, now))
        state["last_run"] = now.date().isoformat()
        await save(session, scope.tenant_id, state)
        return kept
    except Exception:  # noqa: BLE001 - a failed watch must never touch anything else
        logger.warning("pi_research_watch_failed", exc_info=True)
        return 0


def recent(state: dict[str, Any], now: datetime | None = None) -> list[dict[str, str]]:
    """Findings from the last RUN_EVERY_DAYS + 1 days, newest first, for the digest."""
    now = now or datetime.now(UTC)
    since = (now - timedelta(days=RUN_EVERY_DAYS + 1)).date().isoformat()
    items = [f for f in state.get("findings") or [] if str(f.get("found", "")) >= since]
    return items[:SHOWN_IN_DIGEST]


def lines(items: list[dict[str, str]] | None) -> list[str]:
    if not items:
        return []
    return ["New from your research watch:"] + [
        f"- {i['title']} ({i['host']}, {i['found']}) {i['url']}" for i in items
    ]


async def sweep_research_watch(ctx: dict[str, Any]) -> None:
    """Daily cron: run the watch for each workspace that turned it on and is due.

    The name must be unique among the worker's jobs: while it was `sweep`, the team board's own
    `sweep` replaced it in arq's job table and this cron never ran."""
    from app.integrations.http import OutboundClient

    async with ctx["sessions"]() as session:
        rows = list(
            await session.scalars(
                select(PiSettings)
                .where(PiSettings.response_rules["brain"]["research_watch"].as_boolean().is_(True))
                .limit(200)
            )
        )
        outbound = OutboundClient(
            ctx["settings"], ctx["http"], resolver=ctx.get("integration_resolver")
        )
        logger.info("pi_research_watch_sweep workspaces=%d", len(rows))
        for row in rows:
            scope = WorkspaceScope.system(
                row.tenant_id, row.environment_id, frozenset({"pi.read"}), "pi research watch"
            )
            kept = await run_workspace(
                session,
                scope,
                row.response_rules,
                outbound=outbound,
                redis=ctx.get("redis"),
                settings=ctx["settings"],
            )
            logger.info("pi_research_watch_done tenant=%s kept=%d", row.tenant_id, kept)
        await session.commit()
