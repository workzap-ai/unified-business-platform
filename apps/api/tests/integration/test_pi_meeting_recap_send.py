"""The recap reaches the customer only when a person sends it: flag on, takeover first, no price,
question or phone number in the words, one message once, and an audit entry without the words."""

import pytest
from sqlalchemy import select
from test_pi_meeting_data import insight, meeting, workspace

from app.modules.audit.models import AuditEvent
from app.modules.pi.models import PiMessage

pytestmark = pytest.mark.integration
BASE = "/api/v1/pi/meeting-intel"


async def seeded(api, db, number, on=True):
    pi, conv, scope = await workspace(api, db, number)
    brain = {"meeting_intel": True, **({"meeting_actions": True} if on else {})}
    r = await api.patch(
        "/api/v1/pi/settings/response_rules", json={"value": {"pi_mode": "brain", "brain": brain}}
    )
    assert r.status_code == 200, r.text
    m = meeting(scope, conv.customer_id, title="Stock review")
    db.add(m)
    await db.flush()
    db.add(
        insight(
            scope, m.id, kind="decision", text="Count stock every week", review_status="approved"
        )
    )
    mid, cid = m.id, conv.id
    await db.commit()
    return pi, cid, mid


def send(api, mid, **body):
    return api.post(f"{BASE}/{mid}/send-recap", json=body)


async def test_off_until_the_flag_is_on(api, business_db):
    pi, cid, mid = await seeded(api, business_db, "389000001", on=False)
    r = await send(api, mid)
    assert r.status_code == 403 and r.json()["error"]["code"] == "MEETING_ACTIONS_OFF"
    await pi.close()


async def test_unsafe_words_are_refused(api, business_db):
    pi, cid, mid = await seeded(api, business_db, "389000002")
    for words, code in (
        ("Is that fine?", "MEETING_RECAP_REFUSED"),
        ("Great news!", "MEETING_RECAP_REFUSED"),
        ("It will be Rs 5000 a month.", "MEETING_RECAP_REFUSED"),
    ):
        r = await send(api, mid, text=words)
        assert r.status_code == 422 and r.json()["error"]["code"] == code, words
    await pi.close()


async def test_takeover_first_then_the_draft_goes_once(api, business_db):
    pi, cid, mid = await seeded(api, business_db, "389000003")
    early = await send(api, mid)
    assert early.status_code in (409, 422) and early.json()["error"]["code"] == "TAKEOVER_REQUIRED"
    taken = await api.post(f"/api/v1/pi/conversations/{cid}/actions/takeover")
    assert taken.json()["mode"] == "human"
    sent = await send(api, mid)
    assert sent.status_code == 201, sent.text
    assert sent.json()["status"] == "queued" and sent.json()["again"] is False
    business_db.expire_all()
    row = await business_db.get(PiMessage, sent.json()["message_id"])
    assert row.sender_type == "human" and "Count stock every week" in row.body
    again = await send(api, mid, text="Something else entirely.")
    assert again.json()["again"] is True and again.json()["message_id"] == sent.json()["message_id"]
    audit = list(
        await business_db.scalars(
            select(AuditEvent).where(AuditEvent.action == "pi.meeting_recap_sent")
        )
    )
    assert len(audit) == 1 and "Count stock" not in str(audit[0].details)
    await pi.close()
