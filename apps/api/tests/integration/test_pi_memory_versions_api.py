"""Memory search, version trail and chain delete (brief section 2). Real database, no AI."""

from typing import Any

import httpx
import pytest
from sqlalchemy import select
from test_pi_pipeline import pi_workspace

from app.modules.pi.models import PiMemory

pytestmark = pytest.mark.integration


async def one_memory(api: httpx.AsyncClient, pi: Any) -> tuple[Any, dict[str, Any]]:
    await pi.process("Mujhe ek naya website chahiye jaldi", "wamid.ver-1")
    conversation = await pi.conversation()
    memory = (await api.get(f"/api/v1/pi/customers/{conversation.customer_id}/memory")).json()
    assert len(memory) == 1
    return conversation, memory[0]


async def test_a_correction_keeps_the_earlier_version(
    api: httpx.AsyncClient, business_db: Any
) -> None:
    pi = await pi_workspace(api, business_db)
    conversation, first = await one_memory(api, pi)
    fixed = await api.patch(f"/api/v1/pi/memory/{first['id']}", json={"content": "Wants a shop"})
    assert fixed.status_code == 200, fixed.text
    body = fixed.json()
    assert body["version"] == 2 and body["id"] != first["id"]

    current = (await api.get(f"/api/v1/pi/customers/{conversation.customer_id}/memory")).json()
    assert [m["content"] for m in current] == ["Wants a shop"]  # the old wording is not current

    again = await api.patch(f"/api/v1/pi/memory/{body['id']}", json={"content": "Wants a shop 2"})
    assert again.json()["version"] == 3
    history = (await api.get(f"/api/v1/pi/memory/{first['id']}/history")).json()["versions"]
    assert [v["version"] for v in history] == [1, 2, 3]
    assert [v["status"] for v in history] == ["archived", "archived", "active"]
    assert history[0]["content"] == first["content"] and history[2]["content"] == "Wants a shop 2"
    # the same trail is found from any version
    again_history = (await api.get(f"/api/v1/pi/memory/{body['id']}/history")).json()["versions"]
    assert [v["id"] for v in again_history] == [v["id"] for v in history]
    await pi.close()


async def test_correction_rules(api: httpx.AsyncClient, business_db: Any) -> None:
    pi = await pi_workspace(api, business_db)
    conversation, first = await one_memory(api, pi)
    same = await api.patch(f"/api/v1/pi/memory/{first['id']}", json={"content": first["content"]})
    assert same.status_code == 200 and same.json()["id"] == first["id"]  # nothing changed
    second = (
        await api.patch(f"/api/v1/pi/memory/{first['id']}", json={"content": "Wants a shop"})
    ).json()
    old = await api.patch(f"/api/v1/pi/memory/{first['id']}", json={"content": "Wants an app"})
    assert old.status_code == 409  # an earlier version cannot be edited
    back = await api.patch(
        f"/api/v1/pi/memory/{second['id']}", json={"content": first["content"]}
    )  # going back to the first wording must not duplicate or loop
    assert back.status_code == 200, back.text
    assert back.json()["id"] == first["id"] and back.json()["version"] == 3
    history = (await api.get(f"/api/v1/pi/memory/{first['id']}/history")).json()["versions"]
    assert len(history) == 2 and sum(v["status"] == "active" for v in history) == 1
    current = (await api.get(f"/api/v1/pi/customers/{conversation.customer_id}/memory")).json()
    assert [m["content"] for m in current] == [first["content"]]
    await pi.close()


async def test_search_finds_current_and_optionally_earlier_wording(
    api: httpx.AsyncClient, business_db: Any
) -> None:
    pi = await pi_workspace(api, business_db)
    _, first = await one_memory(api, pi)
    await api.patch(f"/api/v1/pi/memory/{first['id']}", json={"content": "Wants a bakery shop"})
    assert (await api.get("/api/v1/pi/memory/search", params={"q": "x"})).status_code == 422
    hit = (await api.get("/api/v1/pi/memory/search", params={"q": "bakery"})).json()
    assert [m["content"] for m in hit["items"]] == ["Wants a bakery shop"]
    assert hit["items"][0]["status"] == "active" and "customer_name" in hit["items"][0]
    old = (await api.get("/api/v1/pi/memory/search", params={"q": "website"})).json()
    assert old["items"] == []
    with_history = (
        await api.get("/api/v1/pi/memory/search", params={"q": "website", "include_history": True})
    ).json()
    assert [m["status"] for m in with_history["items"]] == ["archived"]
    percent = (await api.get("/api/v1/pi/memory/search", params={"q": "100%"})).json()
    assert percent["items"] == []  # wildcards are literal text
    await pi.close()


async def test_delete_removes_every_version_and_other_workspaces_see_nothing(
    api: httpx.AsyncClient, business_db: Any
) -> None:
    pi = await pi_workspace(api, business_db)
    _, first = await one_memory(api, pi)
    second = (
        await api.patch(f"/api/v1/pi/memory/{first['id']}", json={"content": "Wants a shop"})
    ).json()
    api.cookies.clear()
    other = await pi_workspace(api, business_db, number="987654321")
    assert (await api.get("/api/v1/pi/memory/search", params={"q": "shop"})).json()["items"] == []
    assert (await api.get(f"/api/v1/pi/memory/{first['id']}/history")).status_code == 404
    await other.close()
    api.cookies.clear()
    login = await api.post(
        "/api/v1/auth/login",
        json={"email": pi.identity["user"]["email"], "password": "ServiceFlow!Secure234"},
    )
    assert login.status_code == 200, login.text
    api.headers["x-csrf-token"] = api.cookies["platform_csrf"]
    assert (await api.delete(f"/api/v1/pi/memory/{second['id']}")).status_code == 204
    left = list(await business_db.scalars(select(PiMemory)))
    assert left == [], "the earlier wording must not stay behind"
    await pi.close()
