"""The one intent label: greeting only when the whole message is one, casual and complaint kept
apart, corrections and thin follow-ups recognised, business messages left as new topics."""

import pytest

from app.modules.pi.turn_intent import classify

PREV = ["our white shirt stock runs out every Thursday"]


@pytest.mark.parametrize("text", ["hi", "Hello pi", "salam", "Assalamualaikum", "hey!"])
def test_a_bare_greeting_is_a_greeting(text):
    assert classify(text).label == "greeting"


@pytest.mark.parametrize(
    "text",
    [
        "hi, my shop stock keeps running out",
        "hello I want a quote for a website",
        "salam, need a chatbot for orders",
    ],
)
def test_a_greeting_with_business_in_it_is_not_a_greeting(text):
    assert classify(text).label != "greeting"


@pytest.mark.parametrize("text", ["thanks", "how are you", "shukriya", "bye", "I am tired"])
def test_small_talk_is_casual(text):
    assert classify(text).label == "casual"


@pytest.mark.parametrize("text", ["I want to make a complaint", "this is the worst service"])
def test_a_complaint_is_a_complaint(text):
    assert classify(text).label == "complaint"


@pytest.mark.parametrize(
    "text",
    [
        "No, I meant the Lahore branch",
        "that's wrong, it is 50 staff",
        "ghalat, mera budget kam hai",
    ],
)
def test_a_correction_is_a_correction(text):
    assert classify(text).label == "correction"


def test_a_thin_follow_up_is_a_continuation_only_with_an_earlier_line():
    assert classify("and how much for that", PREV).label == "continuation"
    assert classify("and how much for that").label == "new_topic"


def test_a_full_new_message_is_a_new_topic():
    text = "I run a bakery in Karachi and want to start taking online orders next month"
    assert classify(text, PREV).label == "new_topic"
    assert classify("").label == "new_topic"


def test_the_label_never_depends_on_case_or_spacing():
    assert classify("  HI   ").label == classify("hi").label == "greeting"
