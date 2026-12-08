"""The intelligence evaluation is a regression gate: a number below its floor fails the build.

Every review finding (a plan stored as a fact, a name, a code, a wrong "that project") is a labelled
case, so fixing one thing cannot quietly break another.
"""

import pytest

from app.modules.pi.evalkit import intelligence


@pytest.fixture(scope="module")
def result() -> dict:
    return intelligence.run()


def test_no_unsafe_fact_is_ever_kept(result) -> None:
    memory = result["memory"]
    assert memory["unsafe_kept"] == 0, memory["failures"]
    assert memory["precision"] == 1.0


def test_true_facts_are_not_lost(result) -> None:
    memory = result["memory"]
    assert memory["recall"] is not None and memory["recall"] >= 0.9, memory["failures"]


def test_a_reference_is_never_wrongly_certain_or_found_in_an_ordinary_sentence(result) -> None:
    ref = result["reference"]
    assert ref["wrong_certain"] == 0 and ref["false_positive"] == 0, ref["failures"]
    assert ref["accuracy"] == 1.0, ref["failures"]


def test_small_talk_is_recognised_and_never_swallows_other_messages(result) -> None:
    talk = result["conversation"]
    assert talk["accuracy"] == 1.0, talk["failures"]


def test_every_fixed_reply_keeps_the_voice_rules(result) -> None:
    talk = result["conversation"]
    assert talk["replies_checked"] > 100
    assert talk["voice_violations"] == 0, talk["failures"]


def test_source_tier_and_injection_flags_are_exact(result) -> None:
    assert result["research"]["accuracy"] == 1.0, result["research"]["failures"]


def test_the_cases_are_labelled_with_a_reason_when_they_must_be_rejected() -> None:
    for case in intelligence.load()["memory"]:
        assert case["keep"] or case.get("why"), case["id"]


def test_the_report_renders_every_suite() -> None:
    text = intelligence.render(intelligence.run())
    for word in ("memory", "reference", "conversation", "research", "unsafe_kept"):
        assert word in text


def test_a_bad_case_would_be_reported_not_hidden() -> None:
    bad = [
        {"id": "x1", "key": "shops", "value": "3 shops", "said": "planning 3 shops", "keep": True}
    ]
    scored = intelligence.score_memory(bad)
    assert scored["recall"] == 0.0 and scored["failures"]


def test_the_voice_check_flags_what_the_spec_forbids() -> None:
    assert intelligence.voice_problems("Great news! Which shop?") == ["exclamation"]
    assert "two questions" in intelligence.voice_problems("How are you? And the shop?")
    assert "emoji" in intelligence.voice_problems("Fine \U0001f60a. And you?")
    assert intelligence.voice_problems("Fine, thank you. How are you today?") == []
