"""Digest "Still open" with real rows: an old promise and an old staff question show up only
when brain.proactive_digest is on; a closed, fresh or too-old promise does not."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update
from test_pi_brain_problems import adaptive, say, workspace
from test_pi_commitments_flow import model_says, script_promises

from app.modules.pi.models import PiMemory
from app.modules.pi_saas import still_open
from app.shared.scope import WorkspaceScope

pytestmark = pytest.mark.integration


async def test_collect_reports_real_open_promises_only(api, business_db, monkeypatch):
    adaptive(monkeypatch, model_says)
    script_promises(monkeypatch, [{"promises": ["send the logo by Friday"]}])
    pi = await workspace(api, business_db)
    response = await api.patch(
        "/api/v1/pi/settings/response_rules",
        json={"value": {"brain": {"commitments": True, "proactive_digest": True}}},
    )
    assert response.status_code == 200, response.text
    await say(pi, "OK, I'll send the logo by Friday and then we can start", "so-1")
    conversation = await pi.conversation()
    scope = WorkspaceScope.system(
        conversation.tenant_id, conversation.environment_id, frozenset({"pi.read"}), "test"
    )
    now = datetime.now(UTC)

    assert await still_open.collect(business_db, scope, now) == {}  # said today: not yet

    later = now + timedelta(days=5)
    found = await still_open.collect(business_db, scope, later)
    assert found["promises"]["count"] == 1
    assert found["promises"]["items"][0] == {"text": "send the logo by Friday", "days": 5}

    assert await still_open.collect(business_db, scope, now + timedelta(days=30)) == {}  # history

    await business_db.execute(update(PiMemory).values(status="archived"))
    assert await still_open.collect(business_db, scope, later) == {}  # closed
    await pi.close()
