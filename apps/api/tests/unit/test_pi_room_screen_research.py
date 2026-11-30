"""pi reads up on a public site or product seen on a shared screen (owner, 2026-11-30)."""

from types import SimpleNamespace

import numpy as np
import pytest

from app.modules.pi_meetings import room_sight
from app.modules.pi_meetings.room_screen_research import (
    MAX_SITES,
    Research,
    clean_about,
    site_of,
)


@pytest.mark.parametrize(
    "raw, site",
    [
        ("shopify.com", "shopify.com"),
        ("https://www.Canva.com/designs/123", "canva.com"),
        ("app.hubspot.com", "app.hubspot.com"),
        ("none", ""),
        ("Shopify", ""),  # a name, not a domain
        ("google.com", ""),  # a search engine is not a product to learn about
        ("admin.workzap.ai", ""),  # the call's own platform
        ("localhost", ""),
        ("", ""),
    ],
)
def test_only_a_public_domain_is_researched(raw, site) -> None:
    assert site_of(raw) == site


def test_the_kept_summary_has_no_price_and_is_short() -> None:
    about = clean_about(
        "An online store builder for small shops.\n- Plans from $29 a month\n- Themes and payments"
    )
    assert "store builder" in about and "$" not in about and "29" not in about
    assert len(clean_about("word " * 400)) <= 500


async def test_each_site_is_read_once_and_at_most_max_sites() -> None:
    fetched: list[str] = []

    async def fetch(url):
        fetched.append(url)
        return {"text": "home page text"}

    async def summarise(site, text):
        return f"{site} is a tool for shops."

    r = Research(fetch, summarise)
    assert "tool for shops" in await r.learn("shopify.com")
    assert await r.learn("shopify.com") == ""  # already known
    for site in ("a-one.com", "b-two.com", "c-three.com"):
        await r.learn(site)
    assert len(r.known) == MAX_SITES
    assert fetched[0] == "https://shopify.com/" and len(fetched) == MAX_SITES
    assert r.current().startswith("b-two.com")


async def test_an_unreadable_site_or_a_failure_leaves_pi_knowing_nothing_new() -> None:
    async def nothing(url):
        return None

    async def broken(url):
        raise RuntimeError("down")

    async def summarise(site, text):
        return "x"

    assert await Research(nothing, summarise).learn("shopify.com") == ""
    r = Research(broken, summarise)
    assert await r.learn("shopify.com") == "" and r.current() == ""


def test_the_screen_answer_is_split_into_sentence_and_site() -> None:
    assert room_sight.split_site("A store admin page.\nSITE: shopify.com") == (
        "A store admin page.",
        "shopify.com",
    )
    assert room_sight.split_site("A spreadsheet.\nSITE: none") == ("A spreadsheet.", "")
    assert room_sight.split_site("A spreadsheet.") == ("A spreadsheet.", "")


async def test_a_site_is_passed_on_only_with_a_kept_note() -> None:
    W, H = 64, 36
    frame = np.concatenate([np.full(W * H, 100, np.uint8), np.full(W * H // 2, 128, np.uint8)])
    sites: list[str] = []

    async def on_site(site):
        sites.append(site)

    for answer, expected in (
        ("A store admin page.\nSITE: shopify.com", ["shopify.com"]),
        ("SENSITIVE\nSITE: mybank.com", []),  # a private screen: no note, no site
    ):
        sites.clear()

        class Vision:
            def __init__(self, text: str) -> None:
                self.text = text

            async def vision(self, *a, **k):
                return SimpleNamespace(text=self.text)

        s = room_sight.Sight(Vision(answer), None, clock=lambda: 0.0, on_site=on_site)
        s.begin()
        await s.look(frame, W, H)
        assert sites == expected
