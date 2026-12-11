"""Operations view: real counts of model calls, tool calls and channels, scoped to the workspace,
carrying no text from any message, tool input or tool output."""

from decimal import Decimal

import pytest
from sqlalchemy import select
from test_pi_meeting_data import workspace
from test_pi_pipeline import pi_workspace

from app.ai.models import AIUsageEvent
from app.modules.pi.models import PiAgentRun, PiMessage, PiToolCall

pytestmark = pytest.mark.integration


def usage(scope, **kw):
    values = dict(
        provider="openai",
        model="gpt-x",
        alias="fast",
        purpose="reply",
        status="success",
        latency_ms=100,
        input_tokens=10,
        output_tokens=5,
        estimated_cost=Decimal("0.01"),
    )
    values.update(kw)
    return AIUsageEvent(tenant_id=scope.tenant_id, environment_id=scope.environment_id, **values)


async def test_the_view_counts_models_tools_and_channels_for_this_workspace_only(api, business_db):
    rival = await pi_workspace(
        api, business_db, business_type="service_business", number="368200009"
    )
    pi, conv, scope = await workspace(api, business_db, "368200001")
    assert rival.tenant_id != scope.tenant_id
    # One run per message is allowed: reuse the run pi already made, or make one for a message
    # that has none (which message pi processed first is not fixed).
    run = await business_db.scalar(
        select(PiAgentRun).where(PiAgentRun.conversation_id == conv.id).limit(1)
    )
    if run is None:
        message = await business_db.scalar(
            select(PiMessage).where(PiMessage.conversation_id == conv.id).limit(1)
        )
        run = PiAgentRun(
            tenant_id=scope.tenant_id,
            environment_id=scope.environment_id,
            conversation_id=conv.id,
            message_id=message.id,
        )
        business_db.add(run)
        await business_db.flush()
    business_db.add_all(
        [
            usage(scope),
            usage(scope, latency_ms=300, estimated_cost=Decimal("0.03")),
            usage(scope, status="failed", error_kind="timeout", estimated_cost=None),
            usage(scope, model="gpt-new", estimated_cost=None),  # cost could not be estimated
            usage(rival.scope(), model="other-tenant"),
            PiToolCall(
                tenant_id=scope.tenant_id,
                environment_id=scope.environment_id,
                run_id=run.id,
                agent_key="support",
                tool_key="get_order",
                status="success",
                latency_ms=40,
                input={"secret": "PRIVATE-INPUT"},
                output={"secret": "PRIVATE-OUTPUT"},
            ),
            PiToolCall(
                tenant_id=scope.tenant_id,
                environment_id=scope.environment_id,
                run_id=run.id,
                agent_key="support",
                tool_key="get_order",
                status="denied",
                latency_ms=2,
            ),
        ]
    )
    await business_db.commit()

    got = await api.get("/api/v1/pi/operations", params={"days": 7})
    assert got.status_code == 200, got.text
    body = got.json()
    models = {m["model"]: m for m in body["models"]}
    assert "other-tenant" not in models
    main = models["gpt-x"]
    assert main["calls"] == 3 and main["failed"] == 1
    assert main["avg_latency_ms"] == round((100 + 300 + 100) / 3)
    assert main["estimated_cost"] == 0.04 and main["unpriced_calls"] == 0
    assert models["gpt-new"]["unpriced_calls"] == 1
    tools = {(t["tool"], t["status"]): t["calls"] for t in body["tools"]}
    assert tools[("get_order", "success")] == 1 and tools[("get_order", "denied")] == 1
    assert any(c["channel"] == "whatsapp" and c["conversations"] >= 1 for c in body["channels"])
    raw = got.text
    assert "PRIVATE-INPUT" not in raw and "PRIVATE-OUTPUT" not in raw


async def test_the_window_is_bounded(api, business_db):
    await workspace(api, business_db, "368200002")
    for days in (0, 91):
        assert (await api.get("/api/v1/pi/operations", params={"days": days})).status_code == 422


async def test_stored_evaluation_runs_show_newest_first_and_are_capped(api, business_db):
    from app.modules.pi.evalkit import history

    await workspace(api, business_db, "368200003")
    for i in range(history.MAX_RUNS + 2):
        await history.record(
            business_db, {"at": f"2026-12-{i + 1:02d}", "commit": f"c{i}", "baselines": {}}
        )
    await business_db.commit()
    body = (await api.get("/api/v1/pi/operations")).json()["evaluations"]
    assert body["runs_kept"] == history.MAX_RUNS
    assert body["latest"]["commit"] == f"c{history.MAX_RUNS + 1}"
    assert body["previous"]["commit"] == f"c{history.MAX_RUNS}"
