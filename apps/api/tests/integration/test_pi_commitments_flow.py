"""Owner commitments in a real conversation: with brain.commitments on, a promise the owner makes is
kept, shown to pi on the next turn, and closed when they say it is done. Off, no call and no rows.
The structured model is scripted; the store is real (disposable DB)."""

import json
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from test_pi_brain_problems import adaptive, say, workspace
from test_pi_service_conversations import turn

from app.ai.manager import LLMManager
from app.modules.pi import commitments
from app.modules.pi.models import PiMemory

pytestmark = pytest.mark.integration


def model_says(context, n):
    return turn(reply="Noted. That sounds costly.", language="en")


def script_promises(monkeypatch, answers):
    """pi_commitments gets the next scripted answer; every other call stays adaptive."""
    inner = LLMManager.complete_structured
    seen = {"calls": 0, "inputs": []}

    async def complete(self, scope, output, **kwargs):
        if kwargs.get("purpose") == "pi_commitments":
            seen["calls"] += 1
            seen["inputs"].append(json.loads(kwargs["messages"][-1].text()))
            value = commitments.Promises(**answers[min(seen["calls"], len(answers)) - 1])
            return SimpleNamespace(value=value, response=SimpleNamespace(attempts=[]))
        return await inner(self, scope, output, **kwargs)

    monkeypatch.setattr(LLMManager, "complete_structured", complete)
    return seen


async def turn_on(api, on: bool) -> None:
    response = await api.patch(
        "/api/v1/pi/settings/response_rules", json={"value": {"brain": {"commitments": on}}}
    )
    assert response.status_code == 200, response.text


async def open_rows(db, customer_id, status="active"):
    rows = await db.scalars(
        select(PiMemory).where(
            PiMemory.customer_id == customer_id,
            PiMemory.status == status,
            PiMemory.content.like("fact_promise_%"),
        )
    )
    return [m.content.split(": ", 1)[1] for m in rows]


async def test_a_promise_is_kept_raised_next_turn_and_closed_when_done(
    api, business_db, monkeypatch
):
    prompts = adaptive(monkeypatch, model_says)
    seen = script_promises(
        monkeypatch,
        [{"promises": ["send the logo by Friday"]}, {"done": [1]}],
    )
    pi = await workspace(api, business_db)
    await turn_on(api, True)
    await say(pi, "OK, I'll send the logo by Friday and then we can start", "cm-1")
    customer_id = (await pi.conversation()).customer_id
    assert await open_rows(business_db, customer_id) == ["send the logo by Friday"]

    await say(pi, "my shop is open every day of the week", "cm-2")  # no cue: no call
    assert seen["calls"] == 1
    last = json.loads([p for p in prompts if p.startswith("{")][-1])
    assert last["owner_promises"][0].startswith("send the logo by Friday (said ")

    await say(pi, "I sent it just now, please check", "cm-3")
    assert seen["calls"] == 2 and seen["inputs"][-1]["open"] == {"1": "send the logo by Friday"}
    assert await open_rows(business_db, customer_id) == []
    assert await open_rows(business_db, customer_id, "archived") == ["send the logo by Friday"]
    await pi.close()


async def test_a_promise_the_model_invents_is_not_kept(api, business_db, monkeypatch):
    adaptive(monkeypatch, model_says)
    script_promises(monkeypatch, [{"promises": ["send the brochure by Monday"]}])
    pi = await workspace(api, business_db)
    await turn_on(api, True)
    await say(pi, "I'll send the logo by Friday", "cm-4")
    customer_id = (await pi.conversation()).customer_id
    assert await open_rows(business_db, customer_id) == []
    await pi.close()


async def test_off_nothing_is_called_or_kept(api, business_db, monkeypatch):
    adaptive(monkeypatch, model_says)
    seen = script_promises(monkeypatch, [{"promises": ["send the logo by Friday"]}])
    pi = await workspace(api, business_db)
    await say(pi, "I'll send the logo by Friday", "cm-5")
    customer_id = (await pi.conversation()).customer_id
    assert seen["calls"] == 0 and await open_rows(business_db, customer_id) == []
    await pi.close()
