"""Personalisation in a real conversation: with brain.personalise on, a person who writes short
messages makes pi's next prompt carry pace brief; off, the prompt carries nothing. The model is
scripted; the conversation and its history are real (disposable DB)."""

import json

import pytest
from test_pi_brain_problems import adaptive, say, workspace
from test_pi_service_conversations import turn

pytestmark = pytest.mark.integration


def model_says(context, n):
    return turn(reply="Noted. That sounds costly.", language="en")


async def personalise_on(api, on: bool) -> None:
    response = await api.patch(
        "/api/v1/pi/settings/response_rules", json={"value": {"brain": {"personalise": on}}}
    )
    assert response.status_code == 200, response.text


def last_context(prompts):
    return json.loads([p for p in prompts if p.startswith("{")][-1])


async def test_short_messages_give_a_brief_pace_in_the_next_prompt(api, business_db, monkeypatch):
    prompts = adaptive(monkeypatch, model_says)
    pi = await workspace(api, business_db)
    await personalise_on(api, True)
    for i, text in enumerate(["stock kam hai", "bohat kam", "roz ka masla", "kya karun"]):
        await say(pi, text, f"ps-{i}")
    assert last_context(prompts)["owner_style"]["pace"] == "brief"
    await pi.close()


async def test_off_the_prompt_carries_no_style(api, business_db, monkeypatch):
    prompts = adaptive(monkeypatch, model_says)
    pi = await workspace(api, business_db)
    for i, text in enumerate(["stock kam hai", "bohat kam", "roz ka masla", "kya karun"]):
        await say(pi, text, f"pf-{i}")
    assert "owner_style" not in last_context(prompts)
    await pi.close()
