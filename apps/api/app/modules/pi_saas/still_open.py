"""The "Still open" block of the weekly business digest (opt-in `brain.proactive_digest`).

It reuses the digest channel (in-app notice, email only if the owner switched it on); it sends
nothing of its own and writes nothing. Every number comes from rows that exist now:

* promises: customers' own open promises kept by `pi.commitments` ("I'll send the logo by
  Friday"), at least PROMISE_MIN_DAYS old and still inside the two-week window. The text is the
  stored, already redacted, evidence-checked promise; no customer name goes into the digest.
* stuck work: staff questions, replies waiting for approval and hand-offs that have waited
  longer than the limits below. The digest's `waiting_now` already counts what needs someone
  today; this only adds how long it has waited.

Off (the default), `collect` is never called and the digest is exactly as before.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.pi import commitments, ledger, memory_block
from app.modules.pi.models import PiHandoff, PiMemory, PiMessage
from app.modules.pi_saas.models import PiStaffRequest
from app.shared.scope import WorkspaceScope
from app.shared.workspace_repository import WorkspaceRepository

PROMISE_MIN_DAYS = 3
MAX_ITEMS = 3
STAFF_REQUEST_DAYS = 3
APPROVAL_DAYS = 2
HANDOFF_DAYS = 2
OPEN_HANDOFFS = ("open", "assigned", "in_progress")


def enabled(response_rules: dict[str, Any] | None) -> bool:
    brain = (response_rules or {}).get("brain")
    return isinstance(brain, dict) and brain.get("proactive_digest") is True


def _days(then: datetime, now: datetime) -> int:
    return max(0, (now - then).days)


async def collect(
    session: AsyncSession, scope: WorkspaceScope, now: datetime | None = None
) -> dict[str, Any]:
    """{"promises": {...}, "stuck": {...}} from real rows; empty parts are left out."""
    now = now or datetime.now(UTC)

    def repo(model: Any) -> Any:
        return WorkspaceRepository(session, model, scope)

    out: dict[str, Any] = {}

    rows = await session.scalars(
        select(PiMemory)
        .where(
            repo(PiMemory).predicate(),
            PiMemory.status == "active",
            PiMemory.kind == "context",
            PiMemory.content.like(f"{ledger.ROW_PREFIX}{commitments.KEY}%"),
            PiMemory.updated_at >= now - timedelta(days=commitments.OPEN_DAYS),
            PiMemory.updated_at <= now - timedelta(days=PROMISE_MIN_DAYS),
        )
        .order_by(PiMemory.updated_at.asc())
    )
    promises: list[dict[str, Any]] = []
    for row in rows:
        parsed = memory_block.parse_row(row.content)
        if parsed is not None:
            promises.append(
                {"text": parsed[1][: commitments.PROMISE_CHARS], "days": _days(row.updated_at, now)}
            )
    if promises:
        out["promises"] = {"count": len(promises), "items": promises[:MAX_ITEMS]}

    stuck: dict[str, dict[str, int]] = {}
    for key, model, column, limit_days, extra in (
        (
            "staff_questions",
            PiStaffRequest,
            PiStaffRequest.created_at,
            STAFF_REQUEST_DAYS,
            (PiStaffRequest.status == "open",),
        ),
        (
            "replies_to_approve",
            PiMessage,
            PiMessage.created_at,
            APPROVAL_DAYS,
            (PiMessage.status == "pending_approval",),
        ),
        (
            "handoffs",
            PiHandoff,
            PiHandoff.created_at,
            HANDOFF_DAYS,
            (PiHandoff.status.in_(OPEN_HANDOFFS),),
        ),
    ):
        count, oldest = (
            await session.execute(
                select(func.count(), func.min(column))
                .select_from(model)
                .where(repo(model).predicate(), column <= now - timedelta(days=limit_days), *extra)
            )
        ).one()
        if count:
            stuck[key] = {"count": int(count), "oldest_days": _days(oldest, now)}
    if stuck:
        out["stuck"] = stuck
    return out


def lines(still_open: dict[str, Any] | None) -> list[str]:
    """The digest lines for the block (empty when there is nothing to say)."""
    if not still_open:
        return []
    result: list[str] = []
    promises = still_open.get("promises")
    if promises:
        n = promises["count"]
        result.append(f"Still open from your customers ({n}):")
        result += [f"- {p['text']} (said {p['days']} days ago)" for p in promises["items"]]
        if n > len(promises["items"]):
            result.append(f"- and {n - len(promises['items'])} more")
    stuck = still_open.get("stuck") or {}
    labels = {
        "staff_questions": "questions for you",
        "replies_to_approve": "replies waiting for approval",
        "handoffs": "hand-offs to your team",
    }
    parts = [
        f"{stuck[k]['count']} {label} (oldest {stuck[k]['oldest_days']} days)"
        for k, label in labels.items()
        if k in stuck
    ]
    if parts:
        result.append("Waiting longer than usual: " + ", ".join(parts) + ".")
    return result
