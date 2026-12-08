"""The watch against the real store: one run keeps new findings, a second run the same week does
nothing, a run a week later reports only what is new; off or without a key it does nothing."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.modules.pi import research_watch as rw
from app.modules.pi import web_research
from app.shared.scope import WorkspaceScope

pytestmark = pytest.mark.integration

RULES = {"brain": {"research_watch": True, "watch_topics": ["Shopify API changes"]}}
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)


class Redis:
    async def incr(self, key):
        return 1

    async def expire(self, key, seconds):
        return True


def scope():
    return WorkspaceScope.system(uuid4(), uuid4(), frozenset({"pi.read"}), "test")


def fake_search(monkeypatch, urls):
    async def search(outbound, settings, query):
        return [{"url": u, "title": f"Notes {u[-4:]}"} for u in urls], "tavily"

    monkeypatch.setattr(web_research, "search", search)
    monkeypatch.setattr(web_research, "providers", lambda settings: [("tavily", "k")])


async def run(db, s, now, **kw):
    return await rw.run_workspace(
        db, s, RULES, outbound=None, redis=Redis(), settings=SimpleNamespace(), now=now, **kw
    )


async def test_runs_once_a_week_and_reports_only_new_items(business_db, monkeypatch):
    s = scope()
    fake_search(monkeypatch, ["https://developers.shopify.com/aaaa"])
    assert await run(business_db, s, NOW) == 1
    assert await run(business_db, s, NOW + timedelta(days=2)) == 0  # not due
    fake_search(
        monkeypatch, ["https://developers.shopify.com/aaaa", "https://developers.shopify.com/bbbb"]
    )
    assert await run(business_db, s, NOW + timedelta(days=8)) == 1  # only bbbb is new
    state = await rw.load(business_db, s.tenant_id)
    assert [f["url"][-4:] for f in state["findings"]] == ["bbbb", "aaaa"]


async def test_nothing_runs_when_off_or_without_a_key(business_db, monkeypatch):
    s = scope()
    fake_search(monkeypatch, ["https://developers.shopify.com/cccc"])
    off = await rw.run_workspace(
        business_db,
        s,
        {"brain": {}},
        outbound=None,
        redis=Redis(),
        settings=SimpleNamespace(),
        now=NOW,
    )
    assert off == 0
    monkeypatch.setattr(web_research, "providers", lambda settings: [])
    assert await run(business_db, s, NOW) == 0
    assert await rw.load(business_db, s.tenant_id) == {}


async def test_no_budget_means_no_search(business_db, monkeypatch):
    s = scope()
    fake_search(monkeypatch, ["https://developers.shopify.com/dddd"])
    assert (
        await rw.run_workspace(
            business_db, s, RULES, outbound=None, redis=None, settings=SimpleNamespace(), now=NOW
        )
        == 0
    )
