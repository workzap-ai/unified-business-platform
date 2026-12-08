"""The two search keys on the operator platform keys page: registered, mapped to Settings fields
that web research reads, secret (never shown), and parsed as secrets. No database."""

from pydantic import SecretStr

from app.core.config import Settings
from app.modules.pi import web_research
from app.modules.pi_saas import platform_config as pc


def test_both_search_keys_are_registered_in_their_own_group() -> None:
    keys = {k.name: k for k in pc.KEYS}
    for name in ("TAVILY_API_KEY", "BRAVE_SEARCH_API_KEY"):
        key = keys[name]
        assert key.group == "search" and key.kind == "secret" and not key.required
        assert key.where and key.purpose
    assert "search" in {g for g, _ in pc.GROUPS}
    assert len({k.name for k in pc.KEYS}) == len(pc.KEYS)  # no duplicate names


def test_each_key_maps_to_the_settings_field_web_research_reads() -> None:
    fields = Settings.model_fields
    for name, setting in (
        ("TAVILY_API_KEY", "tavily_api_key"),
        ("BRAVE_SEARCH_API_KEY", "brave_search_api_key"),
    ):
        key = next(k for k in pc.KEYS if k.name == name)
        assert key.field == setting and setting in fields
    assert [n for n, _ in web_research.providers(_with(tavily="tvly-abc", brave="bsa-xyz"))] == [
        "tavily",
        "brave",
    ]


def _with(**keys):
    from types import SimpleNamespace

    return SimpleNamespace(
        tavily_api_key=SecretStr(keys["tavily"]) if keys.get("tavily") else None,
        brave_search_api_key=SecretStr(keys["brave"]) if keys.get("brave") else None,
    )


def test_a_saved_value_is_parsed_as_a_secret_and_a_blank_one_is_not_a_key() -> None:
    key = next(k for k in pc.KEYS if k.name == "TAVILY_API_KEY")
    parsed = pc.parse(key, "tvly-abcdef123456")
    assert isinstance(parsed, SecretStr) and parsed.get_secret_value() == "tvly-abcdef123456"
    assert web_research.providers(_with(tavily="tvly-abcdef123456")) == [
        ("tavily", "tvly-abcdef123456")
    ]
    assert web_research.providers(_with()) == []


def test_the_page_listing_shows_a_hint_never_the_search_key() -> None:
    import os

    os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://u:p@127.0.0.1:1/x")
    os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:1/0")
    settings = Settings(
        database_url="postgresql+asyncpg://u:p@127.0.0.1:1/x",
        redis_url="redis://127.0.0.1:1/0",
        tavily_api_key="tvly-supersecretvalue1234",
        _env_file=None,
    )
    items = {i["key"]: i for i in pc.listing(settings)["items"]}
    tavily, brave = items["TAVILY_API_KEY"], items["BRAVE_SEARCH_API_KEY"]
    assert tavily["set"] is True and tavily["source"] == "env" and tavily["hint"].endswith("1234")
    assert "supersecret" not in str(pc.listing(settings))
    assert brave["set"] is False and brave["source"] is None
