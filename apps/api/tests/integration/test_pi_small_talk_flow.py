"""Small talk in a real conversation (spec 2.0.1): with small_talk on, a message that
is only social gets one short line and a question that takes the chat back to the owner, with no
model call and nothing noted; a first message still says pi is an AI. Off, nothing changes."""

import pytest
from sqlalchemy import select
from test_pi_brain_problems import adaptive, say, workspace
from test_pi_service_conversations import turn

from app.ai.manager import LLMManager
from app.modules.pi.models import PiConversation, PiMessage
from app.modules.pi.problem_models import PiProblem

pytestmark = pytest.mark.integration


def model_says(context, n):
    # ends on a statement: pi has asked nothing, so the owner's next words may be small talk
    return turn(reply="Noted. That sounds costly.", language="en")


def model_asks(context, n):
    return turn(reply="Noted. Which items run out first?", language="en")


async def small_talk(api, on: bool) -> None:
    response = await api.patch(
        "/api/v1/pi/settings/response_rules", json={"value": {"brain": {"small_talk": on}}}
    )
    assert response.status_code == 200, response.text


async def replies(db):
    rows = await db.scalars(
        select(PiMessage).where(PiMessage.direction == "outbound").order_by(PiMessage.created_at)
    )
    return [m.body for m in rows]


async def reply_to(pi, db, text, key, known):
    """pi's one new reply to this message. Replies of one transaction share a timestamp and two
    replies may have the same words, so they are told apart by message id, never by position."""
    await say(pi, text, key)
    rows = await db.scalars(select(PiMessage).where(PiMessage.direction == "outbound"))
    new = [m for m in rows if m.id not in known]
    known.update(m.id for m in new)
    assert len(new) == 1, [m.body for m in new]
    return new[0].body


def count_model_calls(monkeypatch):
    seen = {"calls": 0}
    real = LLMManager.complete_structured

    async def counting(self, *args, **kwargs):
        seen["calls"] += 1
        return await real(self, *args, **kwargs)

    monkeypatch.setattr(LLMManager, "complete_structured", counting)
    return seen


async def test_a_first_how_are_you_says_ai_answers_in_one_line_and_asks_about_the_business(
    api, business_db, monkeypatch
):
    adaptive(monkeypatch, model_says)
    seen = count_model_calls(monkeypatch)
    pi = await workspace(api, business_db)
    await small_talk(api, True)
    await say(pi, "How are you?", "st-1")
    [reply] = await replies(business_db)
    assert "an AI from Workzap" in reply  # R-DISC-01
    assert reply.endswith("What does your business do?")
    assert (
        any(line in reply for line in ("All good, thanks for asking.", "All good here, thanks."))
        or "Running fine" in reply
    )  # the small-talk line itself, not only the fixed opening
    assert "!" not in reply and len(reply.split()) <= 30
    assert seen["calls"] == 0  # no model call for small talk
    assert not list(await business_db.scalars(select(PiProblem)))  # nothing noted
    await pi.close()


async def test_roman_urdu_small_talk_mid_chat_gets_a_roman_urdu_line_back_to_the_business(
    api, business_db, monkeypatch
):
    adaptive(monkeypatch, model_says)
    pi = await workspace(api, business_db)
    await small_talk(api, True)
    known: set = set()
    await reply_to(pi, business_db, "stock runs out in two shops", "st-2", known)  # model path
    line = await reply_to(pi, business_db, "Kya haal hai?", "st-3", known)
    assert "!" not in line and len(line.split()) <= 30
    assert line.startswith(("Main ", "Sab ", "Theek ")) and "shukriya" in line
    assert line.endswith("Aaj business mein kya chal raha hai?")  # back to them, in Roman Urdu
    await pi.close()


async def test_thanks_is_answered_briefly_and_nothing_is_noted(api, business_db, monkeypatch):
    adaptive(monkeypatch, model_says)
    pi = await workspace(api, business_db)
    await small_talk(api, True)
    known: set = set()
    await reply_to(pi, business_db, "stock runs out in two shops", "st-5", known)
    before = len(list(await business_db.scalars(select(PiProblem))))
    thanks = await reply_to(pi, business_db, "Thank you PI.", "st-6", known)
    assert thanks.startswith(("You're welcome", "No problem", "Any time"))
    assert thanks.endswith("Anything else on your mind?")
    conversation = (await business_db.scalars(select(PiConversation))).one()
    await business_db.refresh(conversation)
    # the listening loop only (pi's own question moves S1 to S2, as for any question); nothing noted
    assert conversation.flow_state in {"S1_LISTENING", "S2_CLARIFYING"}
    assert len(list(await business_db.scalars(select(PiProblem)))) == before
    await pi.close()


async def test_a_tired_remark_gets_one_kind_line_and_a_question_not_scripted_sympathy(
    api, business_db, monkeypatch
):
    adaptive(monkeypatch, model_says)
    pi = await workspace(api, business_db)
    await small_talk(api, True)
    known: set = set()
    await reply_to(pi, business_db, "stock runs out in two shops", "st-7a", known)
    tired = await reply_to(pi, business_db, "I am tired", "st-7", known)
    assert tired.endswith("What's going on?")
    assert "sorry" not in tired.lower() and "!" not in tired
    await pi.close()


async def test_a_social_phrase_with_business_content_still_goes_to_the_model(
    api, business_db, monkeypatch
):
    adaptive(monkeypatch, model_says)
    seen = count_model_calls(monkeypatch)
    pi = await workspace(api, business_db)
    await small_talk(api, True)
    await say(pi, "thanks, but the stock still runs out every week", "st-8")
    assert seen["calls"] >= 1
    [reply] = await replies(business_db)
    assert "That sounds costly." in reply
    await pi.close()


async def test_nothing_changes_when_small_talk_is_off(api, business_db, monkeypatch):
    adaptive(monkeypatch, model_says)
    seen = count_model_calls(monkeypatch)
    pi = await workspace(api, business_db)
    await say(pi, "How are you?", "st-9")
    assert seen["calls"] >= 1  # the model answers, as it always did
    await pi.close()


async def test_a_thanks_in_answer_to_pis_own_question_is_an_answer_not_small_talk(
    api, business_db, monkeypatch
):
    adaptive(monkeypatch, model_asks)
    seen = count_model_calls(monkeypatch)
    pi = await workspace(api, business_db)
    await small_talk(api, True)
    known: set = set()
    await reply_to(pi, business_db, "stock runs out in two shops", "st-10", known)
    calls = seen["calls"]
    reply = await reply_to(
        pi, business_db, "thanks", "st-11", known
    )  # pi had asked "Which items...?"
    assert seen["calls"] > calls  # the model answered it, as before
    assert reply == "Noted. Which items run out first?"
    await pi.close()


async def test_a_burst_with_a_business_message_is_not_swallowed_by_small_talk(
    api, business_db, monkeypatch
):
    adaptive(monkeypatch, model_says)
    seen = count_model_calls(monkeypatch)
    pi = await workspace(api, business_db)
    await small_talk(api, True)
    await pi.process("stock runs out every week", "st-12")
    await pi.process("thanks", "st-13")  # both arrive before pi answers: one burst
    await pi.deliver_all()
    assert seen["calls"] >= 1  # the business message was answered by the model
    sent = await replies(business_db)
    assert sent and not all(
        r.startswith(("You're welcome", "No problem", "Any time")) for r in sent
    )
    await pi.close()
