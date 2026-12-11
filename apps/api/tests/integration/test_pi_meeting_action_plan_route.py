"""GET /pi/meeting-intel/{id}/action-plan: off unless brain.meeting_actions, shows reviewed stated
items as a proposal and a draft recap, never runs or sends anything."""

import pytest
from test_pi_meeting_data import count, insight, meeting, workspace

from app.modules.pi_saas.models import PiStaffRequest, PiTask

pytestmark = pytest.mark.integration
BASE = "/api/v1/pi/meeting-intel"


async def switch(api, **brain):
    response = await api.patch(
        "/api/v1/pi/settings/response_rules",
        json={"value": {"pi_mode": "brain", "brain": {"meeting_intel": True, **brain}}},
    )
    assert response.status_code == 200, response.text


async def test_off_until_the_workspace_switches_it_on(api, business_db):
    pi, conv, scope = await workspace(api, business_db, "388000001")
    await switch(api)
    m = meeting(scope, conv.customer_id)
    business_db.add(m)
    await business_db.commit()
    got = await api.get(f"{BASE}/{m.id}/action-plan")
    assert got.status_code == 403 and got.json()["error"]["code"] == "MEETING_ACTIONS_OFF"
    await pi.close()


async def test_it_proposes_reviewed_stated_lines_and_writes_nothing(api, business_db):
    pi, conv, scope = await workspace(api, business_db, "388000002")
    await switch(api, meeting_actions=True)
    m = meeting(scope, conv.customer_id)
    business_db.add(m)
    await business_db.flush()
    rows = [
        insight(
            scope,
            m.id,
            kind="action",
            text="Send the design",
            segment_refs=[1],
            owner_label="Staff",
            due_text="Friday",
            review_status="approved",
        ),
        insight(
            scope,
            m.id,
            kind="decision",
            text="Go live by 15 March",
            segment_refs=[0],
            review_status="edited",
            edited_text="Go live on 15 March",
        ),
        insight(scope, m.id, kind="action", text="Not reviewed yet", segment_refs=[1]),
        insight(
            scope, m.id, kind="risk", basis="inferred", text="May slip", review_status="approved"
        ),
    ]
    business_db.add_all(rows)
    await business_db.commit()
    tasks = await count(business_db, PiTask, scope)
    requests = await count(business_db, PiStaffRequest, scope)
    got = await api.get(f"{BASE}/{m.id}/action-plan")
    assert got.status_code == 200, got.text
    data = got.json()
    tools = {line["tool"] for line in data["lines"]}
    assert tools == {"create_staff_task", "write_note"}
    assert [s["text"] for s in data["suggestions"]] == ["May slip"]
    assert (
        "Go live on 15 March" in data["recap_draft"] and "Not reviewed" not in data["recap_draft"]
    )
    assert await count(business_db, PiTask, scope) == tasks
    assert await count(business_db, PiStaffRequest, scope) == requests
    await pi.close()
