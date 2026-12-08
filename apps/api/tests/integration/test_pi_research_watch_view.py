"""The staff view: read-only, permission-gated, never shows a key, shows what was found."""

import pytest
from test_pi_brain_problems import workspace

from app.modules.pi import research_watch

pytestmark = pytest.mark.integration


async def test_the_view_reports_state_without_searching_or_leaking(api, business_db):
    pi = await workspace(api, business_db)
    response = await api.get("/api/v1/pi/research-watch")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["enabled"] is False and body["findings"] == []
    assert body["topics"] == list(research_watch.STARTER_TOPICS) and body["custom_topics"] is False
    assert isinstance(body["has_search_key"], bool) and body["last_run"] is None
    assert "key" not in " ".join(k for k in body if k != "has_search_key")

    saved = await api.patch(
        "/api/v1/pi/settings/response_rules",
        json={
            "value": {"brain": {"research_watch": True, "watch_topics": ["Shopify API changes"]}}
        },
    )
    assert saved.status_code == 200, saved.text
    body = (await api.get("/api/v1/pi/research-watch")).json()
    assert body["enabled"] is True and body["topics"] == ["Shopify API changes"]
    assert body["custom_topics"] is True
    await pi.close()
