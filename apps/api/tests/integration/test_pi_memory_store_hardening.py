"""T-212 (NM2, NM9) on a real database (the AI is mocked, the store is not): retiring one fact key
must not archive another key that only matches because `_` is a LIKE wildcard, and the profile
writer takes a per-customer lock so two turns of one customer cannot both write the same key.
Run on the disposable DB (`. ../../scripts/pi-test-env.sh`)."""

import hashlib
import os

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine
from test_pi_brain_memory import said_turn
from test_pi_brain_problems import adaptive, say, workspace

from app.modules.pi import memory_block
from app.modules.pi.models import PiMemory

pytestmark = pytest.mark.integration


def row(scope, customer_id, content):
    return PiMemory(
        tenant_id=scope.tenant_id,
        environment_id=scope.environment_id,
        customer_id=customer_id,
        kind="context",
        content=content,
        content_hash=hashlib.sha256(content.encode()).hexdigest(),
        status="active",
    )


async def test_retire_archives_only_the_key_it_was_given_not_a_wildcard_lookalike(
    api, business_db, monkeypatch
):
    adaptive(monkeypatch, said_turn)
    pi = await workspace(api, business_db)
    await say(pi, "I run a bakery in Lahore, my name is Ayesha", "hard-1")
    customer_id = (await pi.conversation()).customer_id
    scope = pi.scope()
    business_db.add_all(
        [row(scope, customer_id, "goal_x: first"), row(scope, customer_id, "goalXx: second")]
    )
    await business_db.flush()

    await memory_block.retire(business_db, scope, customer_id, "goal_x")

    status = {
        m.content: m.status
        for m in await business_db.scalars(
            select(PiMemory).where(PiMemory.customer_id == customer_id)
        )
    }
    assert status["goal_x: first"] == "archived"
    assert status["goalXx: second"] == "active"  # `_` is a plain character, not "any one"
    await pi.close()


async def test_the_profile_writer_holds_a_per_customer_lock_until_the_transaction_ends(
    api, business_db, monkeypatch
):
    adaptive(monkeypatch, said_turn)
    pi = await workspace(api, business_db)
    await say(pi, "I run a bakery in Lahore, my name is Ayesha", "hard-2")
    conversation = await pi.conversation()
    await memory_block.refresh(
        business_db,
        pi.scope(),
        conversation,
        profile={"business_type": "cafe"},
        language=None,
        voice_note=False,
        message_id=None,
    )
    # A second connection (another turn of the same customer) cannot take the lock now.
    engine = create_async_engine(os.environ["TEST_DATABASE_URL"])
    try:
        async with engine.connect() as other:
            got = await other.scalar(
                text("select pg_try_advisory_xact_lock(hashtextextended(:key, 0))"),
                {"key": f"pi_memory:{conversation.customer_id}"},
            )
    finally:
        await engine.dispose()
    assert got is False
    await pi.close()
