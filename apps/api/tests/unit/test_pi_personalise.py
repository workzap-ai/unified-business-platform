"""Personalisation (personalise.py): pace from how the owner writes, and not repeating their name.
Pure functions, no model and no database."""

import pytest

from app.modules.pi import personalise


def test_off_unless_exactly_true() -> None:
    assert personalise.enabled({"brain": {"personalise": True}})
    for rules in (None, {}, {"brain": {}}, {"brain": {"personalise": "yes"}}, {"brain": []}):
        assert not personalise.enabled(rules)


def test_a_person_who_writes_very_short_messages_gets_a_brief_pace() -> None:
    assert personalise.pace(["ok", "yes sure", "stock kam hai", "kal aata hun"]) == "brief"


def test_a_person_who_writes_long_messages_gets_a_detailed_pace() -> None:
    long = (
        "We run three shops and each one orders stock separately which causes a lot of waste. " * 2
    )
    assert personalise.pace([long, long, long]) == "detailed"


def test_a_middling_writer_or_too_little_history_gets_no_hint() -> None:
    middle = "We have two shops and the stock is hard to track every week"  # 13 words
    assert personalise.pace([middle, middle, middle, middle]) is None
    assert personalise.pace(["ok", "yes"]) is None  # two messages are not a pattern
    assert personalise.pace([]) is None


def test_only_the_last_six_messages_count() -> None:
    old_long = ["word " * 40] * 10
    assert personalise.pace([*old_long, "ok", "yes", "fine", "sure", "yes", "ok"]) == "brief"


def test_links_and_unspaced_text_are_not_counted() -> None:
    link = "https://example.com/some/very/long/page/path/here"
    assert personalise.pace([link, link, link, "ok"]) is None
    assert personalise.pace(["ok", "yes", "fine", link, link]) == "brief"  # links add nothing
    assert personalise._words("这是一个很长的没有空格的中文消息内容") is None


@pytest.mark.parametrize(
    ("replies", "recent"),
    [
        (["Thanks, Ayesha. Which shop is it?"], True),
        (["Which shop is it?", "ok", "Noted, ayesha."], True),  # any case
        (["Which shop is it?", "Noted."], False),
        (["Ayeshas shop sounds busy."], False),  # a whole word only
        (["Thanks, Ayesha.", "a", "b", "c"], False),  # older than the last three replies
    ],
)
def test_the_name_is_flagged_only_when_pi_used_it_a_moment_ago(replies, recent) -> None:
    assert personalise.name_recently_used(replies, "Ayesha") is recent


def test_no_name_means_nothing_to_flag() -> None:
    assert personalise.name_recently_used(["Thanks, Ayesha."], "") is False
    assert personalise.name_recently_used(["Thanks, A."], "A") is False


def test_the_hint_holds_only_what_is_true_and_is_empty_otherwise() -> None:
    brief = ["ok", "yes", "fine"]
    assert personalise.hint(brief, ["Thanks, Ayesha."], "Ayesha") == {
        "pace": "brief",
        "name_recently_used": True,
    }
    assert personalise.hint(brief, [], "Ayesha") == {"pace": "brief"}
    assert personalise.hint([], [], "") == {}


def test_the_hint_never_tells_pi_to_use_the_name_more() -> None:
    assert "name" not in personalise.hint(["ok", "yes", "fine"], ["Noted."], "Ayesha")
    assert "do not use it" in personalise.SYSTEM_LINE
    assert "one question as the last sentence" in personalise.SYSTEM_LINE
