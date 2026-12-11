"""How pi is running, for the Workzap team: which models answered and what they cost, which tools
ran and how they ended, and how each channel is doing. Read-only counts from real tables
(`ai_usage_events`, `pi_tool_calls`, `pi_conversations`); no message text, no tool input or output,
no customer data. Every query is scoped to the caller's tenant and environment. The evaluation
numbers are platform-wide (they describe pi's code on fixed test sets, not any workspace's data).
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Query
from sqlalchemy import Integer, case, func, select

from app.ai.models import AIUsageEvent
from app.modules.access.dependencies import Scope, Session
from app.modules.pi.evalkit import history
from app.modules.pi.models import PiConversation, PiToolCall
from app.modules.pi.service import require_pi

router = APIRouter(prefix="/pi/operations", tags=["pi-operations"])
GROUP_LIMIT = 50


def _num(value: Any) -> float:
    return round(float(value or 0), 4)


@router.get("")
async def operations(
    scope: Scope, session: Session, days: int = Query(default=7, ge=1, le=90)
) -> dict[str, Any]:
    await require_pi(session, scope, "pi.settings.manage")
    since = datetime.now(UTC) - timedelta(days=days)
    ai = AIUsageEvent
    failed = func.sum(case((ai.status == "failed", 1), else_=0))
    unpriced = func.sum(case(((ai.status == "success") & ai.estimated_cost.is_(None), 1), else_=0))
    model_rows = (
        await session.execute(
            select(
                ai.provider,
                ai.model,
                ai.purpose,
                func.count(),
                failed,
                func.sum(case((ai.fallback.is_(True), 1), else_=0)),
                func.avg(ai.latency_ms),
                func.sum(ai.input_tokens),
                func.sum(ai.output_tokens),
                func.sum(ai.estimated_cost),
                unpriced,
            )
            .where(
                ai.tenant_id == scope.tenant_id,
                ai.environment_id == scope.environment_id,
                ai.created_at >= since,
            )
            .group_by(ai.provider, ai.model, ai.purpose)
            .order_by(func.count().desc())
            .limit(GROUP_LIMIT)
        )
    ).all()
    tc = PiToolCall
    tool_rows = (
        await session.execute(
            select(tc.tool_key, tc.status, func.count(), func.avg(tc.latency_ms))
            .where(
                tc.tenant_id == scope.tenant_id,
                tc.environment_id == scope.environment_id,
                tc.created_at >= since,
            )
            .group_by(tc.tool_key, tc.status)
            .order_by(func.count().desc())
            .limit(GROUP_LIMIT)
        )
    ).all()
    pc = PiConversation
    channel_rows = (
        await session.execute(
            select(
                pc.channel,
                func.count(),
                func.sum(case((pc.mode != "ai", 1), else_=0).cast(Integer)),
            )
            .where(
                pc.tenant_id == scope.tenant_id,
                pc.environment_id == scope.environment_id,
                pc.last_message_at >= since,
            )
            .group_by(pc.channel)
            .order_by(func.count().desc())
            .limit(GROUP_LIMIT)
        )
    ).all()
    runs = await history.load(session)
    return {
        "days": days,
        "evaluations": {
            "latest": runs[0] if runs else None,
            "previous": runs[1] if len(runs) > 1 else None,
            "runs_kept": len(runs),
        },
        "models": [
            {
                "provider": r[0],
                "model": r[1],
                "purpose": r[2],
                "calls": int(r[3]),
                "failed": int(r[4] or 0),
                "fallbacks": int(r[5] or 0),
                "avg_latency_ms": round(float(r[6] or 0)),
                "input_tokens": int(r[7] or 0),
                "output_tokens": int(r[8] or 0),
                "estimated_cost": _num(r[9]),
                # successful calls whose cost could not be estimated (model missing from the price
                # table): the cost above is then a floor, not the whole bill
                "unpriced_calls": int(r[10] or 0),
            }
            for r in model_rows
        ],
        "tools": [
            {
                "tool": r[0],
                "status": r[1],
                "calls": int(r[2]),
                "avg_latency_ms": round(float(r[3] or 0)),
            }
            for r in tool_rows
        ],
        "channels": [
            {"channel": r[0], "conversations": int(r[1]), "with_a_person": int(r[2] or 0)}
            for r in channel_rows
        ],
    }
