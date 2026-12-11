"""Clear chat and delete chat (owner request 2026-12-11), on a real chat in the disposable database.

clear_chat: every message row is gone, the chat starts fresh, the conversation and the customer's
problems stay. delete_chat: the conversation is gone as well, the customer's problems still stay.
"""

from datetime import timedelta

import pytest
from sqlalchemy import func, select, update
from test_pi_brain_problems import adaptive, create, say, workspace
from test_pi_service_conversations import turn

from app.modules.pi.brain_chat_clear import clear_chat, delete_chat
from app.modules.pi.models import PiAgentRun, PiConversation, PiMessage
from app.modules.pi.problem_models import PiProblem

pytestmark = pytest.mark.integration

PROBLEM = "Best-sellers run out in two shops"


async def space_out(db, minutes=2):
    """pi's anti-spam guards count rows by time: move everything stored so far back."""
    gap = timedelta(minutes=minutes)
    await db.execute(update(PiMessage).values(created_at=PiMessage.created_at - gap))
    await db.execute(update(PiAgentRun).values(created_at=PiAgentRun.created_at - gap))
    await db.flush()


def draft(context, _calls):
    said = str(context.get("latest_customer_message") or "")
    if said == PROBLEM:
        return turn(
            reply="Hi, I'm pi, an AI from Workzap. Best-sellers run out. Where does it hurt most?",
            language="en",
            problem_ops=[create("Best-sellers run out", PROBLEM)],
        )
    return turn(reply="Noted. What does it cost you?", language="en")


async def chat(api, business_db, monkeypatch):
    adaptive(monkeypatch, draft)
    pi = await workspace(api, business_db)
    for index, text in enumerate([PROBLEM, "mostly on weekends"], start=1):
        await space_out(business_db)
        await say(pi, text, f"rm-{index}")
        await pi.reply_to(f"rm-{index}")
    return pi


async def count(db, model, *where):
    return await db.scalar(select(func.count()).select_from(model).where(*where))


async def test_clear_chat_removes_messages_and_keeps_the_conversation_and_problems(
    api, business_db, monkeypatch
):
    pi = await chat(api, business_db, monkeypatch)
    conversation = await pi.conversation()
    cid = conversation.id
    assert await count(business_db, PiMessage, PiMessage.conversation_id == cid) >= 4
    problems = await count(business_db, PiProblem)
    assert problems >= 1

    result = await clear_chat(business_db, pi.scope(), cid)
    await business_db.commit()

    assert result["removed"]["messages"] >= 4
    assert await count(business_db, PiMessage, PiMessage.conversation_id == cid) == 0
    await business_db.refresh(conversation)
    assert conversation.summary == "" and conversation.flow_state is None
    assert conversation.last_message_preview == ""
    assert await count(business_db, PiProblem) == problems  # the customer's problems stay
    await pi.close()


async def test_delete_chat_removes_the_conversation_too(api, business_db, monkeypatch):
    pi = await chat(api, business_db, monkeypatch)
    cid = (await pi.conversation()).id
    problems = await count(business_db, PiProblem)

    result = await delete_chat(business_db, pi.scope(), cid)
    await business_db.commit()

    assert result["removed"]["conversation"] == 1
    assert await count(business_db, PiMessage, PiMessage.conversation_id == cid) == 0
    assert await count(business_db, PiConversation, PiConversation.id == cid) == 0
    assert await count(business_db, PiProblem) == problems  # erase_customer owns those
    assert "documents" in result["kept"]
    await pi.close()
