"""With brain.turn_shape on, the model is told the shape of the reply for the kind of turn it is
(complaint, correction, ...). Off, nothing is added. The structured model is scripted."""

import json

import pytest
from test_pi_brain_problems import adaptive, say, workspace
from test_pi_service_conversations import turn

pytestmark = pytest.mark.integration


def model_says(context, n):
    return turn(reply="Noted. That sounds costly.", language="en")


async def flag(api, on: bool) -> None:
    response = await api.patch(
        "/api/v1/pi/settings/response_rules", json={"value": {"brain": {"turn_shape": on}}}
    )
    assert response.status_code == 200, response.text


def contexts(prompts):
    return [json.loads(p) for p in prompts if p.startswith("{")]


async def test_a_correction_carries_a_reply_shape_only_when_on(api, business_db, monkeypatch):
    prompts = adaptive(monkeypatch, model_says)
    pi = await workspace(api, business_db)
    await flag(api, True)
    await say(pi, "we sell mobile covers and chargers", "ts-1")
    await say(pi, "no, I meant the Lahore shop", "ts-2")
    shaped = [c.get("reply_shape") for c in contexts(prompts)]
    assert shaped[0] is None  # an ordinary turn needs no note
    assert "got something wrong" in (shaped[-1] or "")
    assert "Every rule still applies" in shaped[-1]

    await flag(api, False)
    before = len(contexts(prompts))
    await say(pi, "no, I meant the Karachi branch", "ts-3")
    later = contexts(prompts)[before:]
    assert later and all("reply_shape" not in c for c in later)


async def test_a_complaint_carries_a_reply_shape_when_on(api, business_db, monkeypatch):
    prompts = adaptive(monkeypatch, model_says)
    pi = await workspace(api, business_db)
    await flag(api, True)
    await say(pi, "this is the worst service, nobody replied to me", "ts-4")
    # the very first reply carries the AI disclosure and gets no note
    assert "reply_shape" not in contexts(prompts)[0]


async def test_a_second_complaint_gets_the_shape(api, business_db, monkeypatch):
    prompts = adaptive(monkeypatch, model_says)
    pi = await workspace(api, business_db)
    await flag(api, True)
    await say(pi, "we sell mobile covers and chargers", "ts-5")
    await say(pi, "this is the worst service, nobody replied to me", "ts-6")
    assert "unhappy" in contexts(prompts)[-1].get("reply_shape", "")
