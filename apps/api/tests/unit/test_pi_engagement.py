"""Engagement signals (engagement.py): talk or task, brief or detailed, a shared update, and a run
of questions. Pure functions, no model and no database."""

import pytest

from app.modules.pi import engagement


def test_off_unless_exactly_true() -> None:
    assert engagement.enabled({"brain": {"engagement": True}})
    for rules in (None, {}, {"brain": {}}, {"brain": {"engagement": "yes"}}, {"brain": []}):
        assert not engagement.enabled(rules)


@pytest.mark.parametrize(
    "message",
    [
        "Let's discuss how we handle returns",
        "I'm just thinking out loud here about hiring",
        "What do you think about opening on Sundays?",
        "aap ki kya raye hai is par",
        "bas baat karte hain, abhi kuch nahi karna",
        "kya khayal hai, naya shop khol doon?",
    ],
)
def test_a_wish_to_talk_it_through_is_discussion(message) -> None:
    assert engagement.signals(message, [])["mode"] == "discussion"


@pytest.mark.parametrize(
    "message",
    [
        "Please send me the plan",
        "My stock runs out every week",
        "How much does it cost?",
        "ok",
    ],
)
def test_ordinary_task_messages_are_not_discussion(message) -> None:
    assert "mode" not in engagement.signals(message, [])


@pytest.mark.parametrize(
    "message",
    [
        "Can you explain in detail how this would work?",
        "walk me through it step by step",
        "tafseel se batao",
        "please explain it properly",
    ],
)
def test_an_ask_for_a_fuller_explanation_is_detailed(message) -> None:
    assert engagement.depth(message) == "detailed"


@pytest.mark.parametrize("message", ["Do you work on Sundays?", "Is it free?", "kya yeh free hai?"])
def test_a_short_plain_question_gets_a_brief_answer(message) -> None:
    assert engagement.depth(message) == "brief"


@pytest.mark.parametrize(
    "message",
    [
        "We have three shops and the stock moves between them every week, is that a problem?",
        "Can you check this?",
        "What do you think?",
        "stock kam hai",
    ],
)
def test_a_long_question_a_request_or_a_statement_has_no_depth_signal(message) -> None:
    assert engagement.depth(message) is None


def test_an_explicit_ask_for_detail_beats_a_short_message() -> None:
    assert engagement.depth("In detail?") == "detailed"


@pytest.mark.parametrize(
    "message",
    [
        "We just opened a second shop in Karachi",
        "sales doubled since last month",
        "I hired two new staff",
        "naya shop khola hai humne",
        "our orders went up a lot",
    ],
)
def test_news_about_the_business_is_an_update(message) -> None:
    assert engagement.signals(message, [])["update"] is True


@pytest.mark.parametrize(
    "message",
    ["We need to hire two people", "I want to open a second shop", "how do I get customers?"],
)
def test_a_wish_or_question_is_not_an_update(message) -> None:
    assert "update" not in engagement.signals(message, [])


def test_a_run_of_questions_is_flagged_only_from_three_in_a_row() -> None:
    q = "Which shop is it?"
    s = "Noted."
    assert engagement.question_streak([s, q, q]) == 2
    assert engagement.question_streak([q, s, q, q, q]) == 3
    assert engagement.question_streak([q, q, q, s]) == 0
    assert "question_streak" not in engagement.signals("ok", [s, q, q])
    assert engagement.signals("ok", [s, q, q, q])["question_streak"] == 3
    assert engagement.question_streak(["Kaun si dukaan؟"]) == 1
    assert engagement.question_streak([]) == 0


def test_nothing_to_say_is_an_empty_block_and_the_line_keeps_the_rules() -> None:
    assert engagement.signals("stock kam hai", ["Noted."]) == {}
    line = engagement.SYSTEM_LINE
    assert "one question as the last sentence" in line and "no emoji" in line
    assert "beats owner_style pace" in line
