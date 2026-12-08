"""Engagement in a real conversation: with brain.engagement on, a message that asks to talk
something through puts mode discussion in pi's prompt; off, nothing is added. The model is
scripted; the conversation is real (disposable DB)."""

import json

import pytest
from test_pi_brain_problems import adaptive, say, workspace
from test_pi_service_conversations import turn

pytestmark = pytest.mark.integration


def model_says(context, n):
    return turn(reply="Noted. That sounds costly.", language="en")


async def engagement_on(api, on: bool) -> None:
    response = await api.patch(
        "/api/v1/pi/settings/response_rules", json={"value": {"brain": {"engagement": on}}}
    )
    assert response.status_code == 200, response.text


def last_context(prompts):
    return json.loads([p for p in prompts if p.startswith("{")][-1])


async def test_a_wish_to_talk_puts_discussion_in_the_next_prompt(api, business_db, monkeypatch):
    prompts = adaptive(monkeypatch, model_says)
    pi = await workspace(api, business_db)
    await engagement_on(api, True)
    await say(pi, "Let's discuss how I handle returns, I am just thinking aloud", "eg-1")
    assert last_context(prompts)["engagement"]["mode"] == "discussion"
    await say(pi, "We just opened a second shop in Karachi", "eg-2")
    assert last_context(prompts)["engagement"]["update"] is True
    await pi.close()


async def test_off_the_prompt_carries_no_engagement(api, business_db, monkeypatch):
    prompts = adaptive(monkeypatch, model_says)
    pi = await workspace(api, business_db)
    await say(pi, "Let's discuss how I handle returns, I am just thinking aloud", "eo-1")
    assert "engagement" not in last_context(prompts)
    await pi.close()
