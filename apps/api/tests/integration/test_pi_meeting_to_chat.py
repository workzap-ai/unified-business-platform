"""Room-to-chat continuity: what a reviewer approved from this customer's calls reaches the
chat's context, and nothing else does (no pending, rejected, inferred or other-customer items)."""

import pytest
from test_pi_meeting_data import insight, meeting, workspace

from app.modules.pi import context_memory as cm

pytestmark = pytest.mark.integration


async def test_only_approved_stated_call_items_of_this_customer_reach_the_chat(api, business_db):
    pi, conv, scope = await workspace(api, business_db, "368100001")
    mine = meeting(scope, conv.customer_id, title="Kickoff")
    other = meeting(scope, None, title="Somebody else")
    business_db.add_all([mine, other])
    await business_db.flush()
    rows = [
        insight(
            scope,
            mine.id,
            kind="next_step",
            text="Send the layout by Friday",
            review_status="approved",
        ),
        insight(
            scope,
            mine.id,
            kind="question",
            text="Which branch opens first",
            review_status="edited",
            edited_text="Which branch opens first, Lahore or Okara",
        ),
        insight(
            scope, mine.id, kind="action", text="Draft nobody checked", review_status="pending"
        ),
        insight(scope, mine.id, kind="action", text="Rejected idea", review_status="rejected"),
        insight(
            scope,
            mine.id,
            kind="action",
            text="Model guess",
            basis="inferred",
            review_status="approved",
        ),
        insight(scope, mine.id, kind="summary", text="A recap", review_status="approved"),
        insight(
            scope,
            other.id,
            kind="next_step",
            text="Another customer's secret",
            review_status="approved",
        ),
    ]
    business_db.add_all(rows)
    await business_db.commit()

    bundle = await cm.build_context(business_db, scope, customer_id=conv.customer_id)
    items = [d for d in bundle.decisions if d.kind.startswith("meeting_")]
    texts = sorted(d.text for d in items)
    assert texts == [
        "Send the layout by Friday",
        "Which branch opens first, Lahore or Okara",
    ]
    assert {d.kind for d in items} == {"meeting_next_step", "meeting_question"}
    assert all(d.status == "approved" and d.actor == "staff" for d in items)
    blob = " ".join(d.text for d in bundle.decisions)
    for leaked in ("Draft nobody", "Rejected idea", "Model guess", "secret"):
        assert leaked not in blob
