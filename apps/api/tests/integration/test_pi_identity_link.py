"""Identity link: a number resolves to one known customer deterministically, and a meeting
only ever gets a *suggestion* from it, which staff confirm; nothing is linked or created."""

import pytest
from sqlalchemy import func, select
from test_pi_meeting_data import workspace
from test_pi_meeting_routes import BASE, switch_on

from app.modules.customers.models import Customer
from app.modules.customers.service import CustomerService

pytestmark = pytest.mark.integration


async def test_an_exact_whatsapp_id_beats_a_phone_match(api, business_db):
    pi, conv, scope = await workspace(api, business_db, "368000001")
    service = CustomerService(business_db, scope)
    digits = "923001112233"
    by_phone = await service.customers.add(
        service.customers.new(name="Phone only", phone=f"+{digits}", tags=[])
    )
    by_id = await service.customers.add(
        service.customers.new(name="Id owner", phone="+923009990000", whatsapp_id=digits, tags=[])
    )
    await business_db.flush()
    for _ in range(3):
        found, created = await service.resolve_whatsapp(digits, "Someone")
        assert created is False
        assert found.id == by_id.id != by_phone.id


async def test_a_phone_match_is_a_suggestion_only(api, business_db):
    pi, conv, scope = await workspace(api, business_db, "368000002")
    await switch_on(api)
    known = await business_db.get(Customer, conv.customer_id)
    before = await business_db.scalar(select(func.count()).select_from(Customer))
    hit = await api.get(f"{BASE}/customer-suggestions", params={"phone": known.phone})
    assert hit.status_code == 200, hit.text
    assert [s["id"] for s in hit.json()["suggestions"]] == [str(known.id)]
    assert set(hit.json()["suggestions"][0]) == {"id", "name"}
    for phone in ("+15550001111", "not a number"):
        miss = await api.get(f"{BASE}/customer-suggestions", params={"phone": phone})
        assert miss.status_code == 200
        assert miss.json() == {"suggestions": []}
    assert await business_db.scalar(select(func.count()).select_from(Customer)) == before
