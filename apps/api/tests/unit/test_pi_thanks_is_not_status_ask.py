"""T-213 (audit NC2): a thank-you that holds a status word ("ho gaya") is not a request for a
project status list. A real status question is still one, in every phrasing it had before."""

import pytest

from app.modules.pi.service_conversation import (
    is_status_ask,
    status_lines,
    status_missed,
    unasked_status,
)

DEALS = [
    {"project": "Website", "status": "in progress", "next": "design review"},
    {"project": "Logo", "status": "delivered", "next": "feedback"},
]


@pytest.mark.parametrize(
    "message",
    [
        "acha ho gaya, shukriya",
        "ok ho gaya thanks",
        "Thanks, that's done",
        "theek hai ho gaya shukria",
        "thank you, kya hua tha woh sab clear ho gaya",
        "mehrbani, kaam ho gaya",
    ],
)
def test_a_thank_you_with_a_status_word_is_not_a_status_ask(message):
    assert is_status_ask(message) is False


@pytest.mark.parametrize(
    "message",
    [
        "status?",
        "any update?",
        "kab tak ho jayega",
        "ho gaya?",
        "kya hua?",
        "where is my project",
        "thanks, any update on the website?",
        "shukriya, kab tak milega",
        "what is the status of the proposal",
        "shukriya, mere project ka kya hua",
    ],
)
def test_a_real_status_question_is_still_a_status_ask(message):
    assert is_status_ask(message) is True


def test_a_thank_you_is_not_rewritten_into_a_status_list():
    context = {"project_deals": DEALS, "latest_customer_message": "acha ho gaya, shukriya"}
    assert status_missed("You're welcome. Anything else you need?", context) is None


def test_a_thank_you_reply_that_lists_statuses_is_flagged_as_unasked():
    context = {"project_deals": DEALS, "latest_customer_message": "acha ho gaya, shukriya"}
    listed = "Here's the current status of your projects: Website in progress."
    assert unasked_status(listed, context)


def test_a_real_status_question_still_gets_the_per_project_lines():
    context = {"project_deals": DEALS, "latest_customer_message": "any update?"}
    assert status_missed("It is going fine.", context)
    built = status_lines(context)
    assert built.count("• ") == 2 and status_missed(built, context) is None
