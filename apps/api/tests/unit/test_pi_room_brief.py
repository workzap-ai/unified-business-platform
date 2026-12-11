import pytest

from app.modules.pi_meetings.room_brief import cap


def test_a_short_reply_is_unchanged():
    assert cap("Ten a day adds up. How many staff do you have?") == (
        "Ten a day adds up. How many staff do you have?",
        "",
    )
    assert cap("One line.") == ("One line.", "")


def test_a_long_statement_keeps_two_sentences_and_writes_the_rest():
    said, written = cap("First. Second. Third. Fourth.")
    assert said == "First. Second." and written == "Third. Fourth."


def test_the_closing_question_is_always_still_the_last_thing_said():
    said, written = cap("First point. Second point. Third point. Which one first?")
    assert said == "First point. Which one first?"
    assert written == "Second point. Third point."
    assert said.endswith("?")


def test_the_urdu_question_mark_counts():
    said, written = cap("Pehli baat. Doosri baat. Teesri baat. Kaun si pehle؟")
    assert said.endswith("؟") and "Teesri baat." in written


def test_decimals_and_times_are_not_sentence_ends():
    said, written = cap("It costs about 3.5 hours a week. That adds up. Worth a look.")
    assert said == "It costs about 3.5 hours a week. That adds up." and written == "Worth a look."


def test_nothing_is_lost_or_reworded():
    text = "A one. B two. C three. D four? E five. F six?"
    said, written = cap(text)
    assert sorted((said + " " + written).split()) == sorted(text.split())


@pytest.mark.parametrize("text", ["", "   "])
def test_empty_is_safe(text):
    assert cap(text) == ("", "")
