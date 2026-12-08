"""T-210 (audit NM1): the chat path ranks the bundle's records for the owner's message and THEN cuts
them, so a relevant record far down a long history is kept. The list goes to the model with every
call (the whole context is dumped), so it must stay bounded."""

import json
from types import SimpleNamespace

from app.modules.pi import context_memory, service_conversation

RELEVANT = "owner decided delivery only on Fridays"


def _records(n: int, relevant_at: int) -> list[dict[str, str]]:
    rows = [
        {"source": "messages", "kind": "message", "status": "", "text": f"general chat line {i}"}
        for i in range(n)
    ]
    rows[relevant_at] = {
        "source": "decisions",
        "kind": "decision",
        "status": "active",
        "text": RELEVANT,
    }
    return rows


def _shape(monkeypatch, rows, query=""):
    monkeypatch.setattr(context_memory, "known_records", lambda _memory: rows)
    return service_conversation._chat_known_records(SimpleNamespace(), query)


def test_a_relevant_record_far_down_the_list_is_kept_when_the_owner_asks_about_it(monkeypatch):
    shaped = _shape(monkeypatch, _records(60, relevant_at=55), "when is delivery? Fridays?")
    assert RELEVANT in [r["text"] for r in shaped]


def test_the_list_that_reaches_the_model_stays_bounded(monkeypatch):
    shaped = _shape(monkeypatch, _records(270, relevant_at=200), "delivery on Fridays")
    assert len(shaped) == service_conversation.CHAT_KNOWN_LIMIT == 40
    assert RELEVANT in [r["text"] for r in shaped]
    assert len(json.dumps(shaped)) < 20_000  # the prompt-size bound the old [:40] gave


def test_with_no_query_the_bundles_own_order_and_cut_are_unchanged(monkeypatch):
    rows = _records(60, relevant_at=55)
    shaped = _shape(monkeypatch, rows, "")
    assert [r["text"] for r in shaped] == [r["text"] for r in rows[:40]]


def test_each_chat_record_keeps_only_the_fields_the_prompt_needs(monkeypatch):
    row = {
        "source": "facts",
        "text": "bakery in Lahore",
        "kind": "trade",
        "status": "owner_said",
        "tenant_id": "t1",
        "environment_id": "e1",
        "customer_id": "c1",
        "secret_extra": "must not pass",
    }
    (shaped,) = _shape(monkeypatch, [row])
    assert shaped["scope"] == {"tenant_id": "t1", "environment_id": "e1", "customer_id": "c1"}
    assert "secret_extra" not in shaped
