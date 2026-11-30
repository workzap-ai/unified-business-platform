"""Cached prompt tokens are reported when the provider says so, and the room's reply prompt keeps
its stable part first (a cache works on the beginning of a prompt that repeats)."""

from types import SimpleNamespace

from app.ai.providers.openai import OpenAICompatibleProvider
from app.ai.types import Usage
from app.modules.pi_meetings import voice


def parse(usage):
    data = {
        "model": "m",
        "choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}],
        "usage": usage,
    }
    return OpenAICompatibleProvider._parse_chat(SimpleNamespace(name="openai"), data, "m")


def test_cached_tokens_are_read_from_the_provider_usage():
    got = parse(
        {
            "prompt_tokens": 1500,
            "completion_tokens": 20,
            "prompt_tokens_details": {"cached_tokens": 1024},
        }
    )
    assert got.usage == Usage(1500, 20, 1024)


def test_no_details_means_unknown_not_zero():
    assert parse({"prompt_tokens": 10, "completion_tokens": 5}).usage.cached_tokens is None
    assert parse({"prompt_tokens": 10, "prompt_tokens_details": "x"}).usage.cached_tokens is None


def test_the_reply_system_prompt_is_long_enough_to_be_cached_and_starts_the_same_way():
    # OpenAI caches the longest repeated beginning of a prompt of 1024 tokens or more (about four
    # characters a token). The memory note and the persona are appended AFTER this fixed text.
    assert len(voice.SYSTEM) // 4 >= 1024
    source = open(voice.__file__, encoding="utf-8").read()
    assert "system = SYSTEM + (MEMORY_NOTE" in source  # the variable parts come after the rules
