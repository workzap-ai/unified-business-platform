"""B6 S6: the stated-facts ledger on a real database (the AI is mocked, the store is not): facts
carry across a new conversation, a correction keeps the old value as history, a fact older than 90
days is not read and a restatement renews it, another tenant or customer sees none of it, and
erasing the customer removes it. Run on the disposable DB (`. ../../scripts/pi-test-env.sh`)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select
from test_pi_brain_memory import said_turn
from test_pi_brain_problems import adaptive, say, workspace

from app.modules.pi import ledger
from app.modules.pi.brain_erase import erase_customer
from app.modules.pi.models import PiMemory
from app.shared.scope import WorkspaceScope

pytestmark = pytest.mark.integration


async def customer_of(pi, db, monkeypatch):
    adaptive(monkeypatch, said_turn)
    await say(pi, "I run a bakery in Lahore, my name is Ayesha", "led-1")
    return (await pi.conversation()).customer_id


async def rows(db, customer_id, status=None):
    query = select(PiMemory).where(PiMemory.customer_id == customer_id)
    if status:
        query = query.where(PiMemory.status == status)
    return {m.content: m for m in await db.scalars(query) if m.content.startswith("fact_")}


async def test_a_stated_fact_is_kept_read_back_and_a_correction_keeps_the_old_one_as_history(
    api, business_db, monkeypatch
):
    pi = await workspace(api, business_db)
    customer_id = await customer_of(pi, business_db, monkeypatch)
    scope = pi.scope()
    assert await ledger.refresh(business_db, scope, customer_id, {"shops": "4"}, None) == ["shops"]
    assert (await ledger.load(business_db, scope, customer_id))["shops"][0] == "4"
    await ledger.refresh(business_db, scope, customer_id, {"shops": "5"}, None)
    await business_db.commit()
    assert (await ledger.load(business_db, scope, customer_id))["shops"][0] == "5"
    assert "fact_shops: 4" in await rows(business_db, customer_id, "archived")
    assert "fact_shops: 5" in await rows(business_db, customer_id, "active")
    await pi.close()


async def test_the_ledger_never_leaks_into_the_ten_profile_keys(api, business_db, monkeypatch):
    from app.modules.pi import memory_block

    pi = await workspace(api, business_db)
    customer_id = await customer_of(pi, business_db, monkeypatch)
    await ledger.refresh(business_db, pi.scope(), customer_id, {"shops": "4"}, None)
    await business_db.commit()
    conversation = await pi.conversation()
    known = await memory_block.load(business_db, pi.scope(), conversation, None)
    assert "fact_shops" not in known.facts and "shops" not in known.facts
    assert known.facts.get("name") == "Ayesha"  # the profile keys are untouched
    await pi.close()


async def test_a_fact_older_than_90_days_is_not_read_and_a_restatement_renews_it(
    api, business_db, monkeypatch
):
    pi = await workspace(api, business_db)
    customer_id = await customer_of(pi, business_db, monkeypatch)
    scope = pi.scope()
    old = datetime.now(UTC) - timedelta(days=100)
    await ledger.refresh(business_db, scope, customer_id, {"shops": "4"}, None, now=old)
    assert await ledger.load(business_db, scope, customer_id) == {}  # expired
    await ledger.refresh(business_db, scope, customer_id, {"shops": "4"}, None)  # said again
    assert (await ledger.load(business_db, scope, customer_id))["shops"][0] == "4"
    assert len(await rows(business_db, customer_id)) == 1  # renewed, not duplicated
    await pi.close()


async def test_another_tenant_sees_nothing_of_the_ledger(api, business_db, monkeypatch):
    pi = await workspace(api, business_db)
    customer_id = await customer_of(pi, business_db, monkeypatch)
    scope = pi.scope()
    await ledger.refresh(business_db, scope, customer_id, {"shops": "4"}, None)
    stranger = WorkspaceScope(
        tenant_id=uuid4(), environment_id=scope.environment_id, permissions=scope.permissions
    )
    other_env = WorkspaceScope(
        tenant_id=scope.tenant_id, environment_id=uuid4(), permissions=scope.permissions
    )
    assert await ledger.load(business_db, stranger, customer_id) == {}
    assert await ledger.load(business_db, other_env, customer_id) == {}
    assert await ledger.load(business_db, scope, uuid4()) == {}  # another customer
    await pi.close()


async def test_erasing_the_customer_removes_the_ledger_rows(api, business_db, monkeypatch):
    pi = await workspace(api, business_db)
    customer_id = await customer_of(pi, business_db, monkeypatch)
    scope = pi.scope()
    await ledger.refresh(business_db, scope, customer_id, {"shops": "4", "pos_tool": "Excel"}, None)
    await ledger.refresh(business_db, scope, customer_id, {"shops": "5"}, None)  # archived row too
    await business_db.commit()
    assert await rows(business_db, customer_id)
    await erase_customer(business_db, scope, customer_id)
    await business_db.commit()
    assert not await rows(business_db, customer_id)
    await pi.close()


async def test_an_expired_fact_is_archived_by_the_next_write_so_retention_is_bounded(
    api, business_db, monkeypatch
):
    pi = await workspace(api, business_db)
    customer_id = await customer_of(pi, business_db, monkeypatch)
    scope = pi.scope()
    old = datetime.now(UTC) - timedelta(days=100)
    await ledger.refresh(business_db, scope, customer_id, {"shops": "4"}, None, now=old)
    await ledger.refresh(business_db, scope, customer_id, {"pos_tool": "Excel"}, None)
    await business_db.commit()
    assert "fact_shops: 4" in await rows(business_db, customer_id, "archived")
    assert set(await rows(business_db, customer_id, "active")) == {"fact_pos_tool: Excel"}
    await pi.close()


async def test_ledger_history_is_pruned_apart_from_the_profile_facts_history(
    api, business_db, monkeypatch
):
    from app.modules.pi import memory_block

    adaptive(monkeypatch, said_turn)
    pi = await workspace(api, business_db)
    await say(pi, "I run a bakery in Lahore, my name is Ayesha", "led-p1")
    await say(pi, "Actually we moved to Karachi", "led-p2")  # archives "location: Lahore"
    customer_id = (await pi.conversation()).customer_id
    scope = pi.scope()
    for n in range(1, 36):  # 35 corrections of one ledger fact
        await ledger.refresh(business_db, scope, customer_id, {"shops": str(n)}, None)
    await business_db.commit()
    archived_ledger = await rows(business_db, customer_id, "archived")
    assert len(archived_ledger) <= memory_block.MAX_ARCHIVED
    profile_history = {
        m.content
        for m in await business_db.scalars(
            select(PiMemory).where(
                PiMemory.customer_id == customer_id, PiMemory.status == "archived"
            )
        )
    }
    assert "location: Lahore" in profile_history  # a ledger correction never prunes it
    await pi.close()


async def test_the_profile_load_ignores_ledger_rows_even_when_there_are_many(
    api, business_db, monkeypatch
):
    from app.modules.pi import memory_block

    pi = await workspace(api, business_db)
    customer_id = await customer_of(pi, business_db, monkeypatch)
    scope = pi.scope()
    for key in ledger.LEDGER_KEYS:
        await ledger.refresh(business_db, scope, customer_id, {key: "x1"}, None)
    await business_db.commit()
    known = await memory_block.load(business_db, scope, await pi.conversation(), None)
    assert known.facts.get("name") == "Ayesha"
    assert not any(k.startswith(ledger.ROW_PREFIX) for k in known.facts)
    await pi.close()


async def test_a_recent_change_of_an_amount_shows_the_earlier_value_and_old_ones_do_not(
    api, business_db, monkeypatch
):
    pi = await workspace(api, business_db)
    customer_id = await customer_of(pi, business_db, monkeypatch)
    scope = pi.scope()
    now = datetime.now(UTC)
    await ledger.refresh(business_db, scope, customer_id, {"shops": "4", "pos_tool": "Excel"}, None)
    await ledger.refresh(business_db, scope, customer_id, {"shops": "5", "pos_tool": "Tally"}, None)
    await business_db.commit()
    found = await ledger.load(business_db, scope, customer_id)
    assert await ledger.earlier_values(business_db, scope, customer_id, found, now) == {
        "shops": "4"
    }
    assert "earlier said 4" in ledger.build(found, {"shops": "4"})["shops"]
    later = now + timedelta(days=ledger.CHANGE_DAYS + 1)  # no longer news: just the current fact
    assert await ledger.earlier_values(business_db, scope, customer_id, found, later) == {}
    await pi.close()


async def test_commitments_are_kept_closed_expired_capped_and_erased(api, business_db, monkeypatch):
    from app.modules.pi import commitments

    pi = await workspace(api, business_db)
    customer_id = await customer_of(pi, business_db, monkeypatch)
    scope = pi.scope()
    now = datetime.now(UTC)
    await commitments.refresh(business_db, scope, customer_id, ["send the logo"], [], None, now=now)
    await commitments.refresh(business_db, scope, customer_id, ["send the logo"], [], None, now=now)
    open_now = await commitments.load(business_db, scope, customer_id, now)
    assert [t for _, t, _ in open_now] == [
        "send the logo"
    ]  # the same promise is renewed, not doubled
    assert await ledger.load(business_db, scope, customer_id) == {}  # not a ledger fact
    from app.modules.pi import memory_block

    known = await memory_block.load(business_db, scope, await pi.conversation(), None)
    assert not any("promise" in k for k in known.facts)  # not a profile fact either

    await commitments.refresh(business_db, scope, customer_id, [], ["send the logo"], None, now=now)
    assert await commitments.load(business_db, scope, customer_id, now) == []  # closed
    assert any("send the logo" in c for c in await rows(business_db, customer_id, "archived"))

    for i, text in enumerate(["first job", "second job", "third job", "fourth job"]):
        await commitments.refresh(
            business_db, scope, customer_id, [text], [], None, now=now + timedelta(minutes=i)
        )
    kept = [t for _, t, _ in await commitments.load(business_db, scope, customer_id, now)]
    assert kept == ["fourth job", "third job", "second job"]  # at most three, newest first

    later = now + timedelta(days=commitments.OPEN_DAYS + 1)
    assert (
        await commitments.load(business_db, scope, customer_id, later) == []
    )  # two weeks, then history
    stranger = WorkspaceScope(
        tenant_id=uuid4(), environment_id=scope.environment_id, permissions=scope.permissions
    )
    assert await commitments.load(business_db, stranger, customer_id, now) == []
    await business_db.commit()
    await erase_customer(business_db, scope, customer_id)
    await business_db.commit()
    assert not await rows(business_db, customer_id)
    await pi.close()
