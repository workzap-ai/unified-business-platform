"""Intent baseline: how often the one intent label is right on a hand-labelled set.

A measured floor, not a claim of accuracy: the set is small and written by hand. Messages mix
English and Roman Urdu. Raise a floor when the labeller improves; a fall fails the test."""

import pytest

from app.modules.pi.turn_intent import classify

PREV = ["our white shirt stock runs out every Thursday"]
SET = [
    ("greeting", "hi", False),
    ("greeting", "Hello", False),
    ("greeting", "salam", False),
    ("greeting", "assalamualaikum", False),
    ("greeting", "hi pi", False),
    ("casual", "thanks", False),
    ("casual", "shukriya", False),
    ("casual", "how are you", False),
    ("casual", "aap kaise hain", False),
    ("casual", "ok bye", False),
    ("complaint", "I want to make a complaint", False),
    ("complaint", "this is the worst service", False),
    ("complaint", "mujhe shikayat hai", False),
    ("correction", "No, I meant the Lahore branch", False),
    ("correction", "that's wrong, we have 5 staff", False),
    ("correction", "ghalat, mera budget kam hai", False),
    ("correction", "actually it is Faisalabad", False),
    ("continuation", "and how much for that", True),
    ("continuation", "wahi wala?", True),
    ("continuation", "what about delivery", True),
    ("new_topic", "I run a bakery in Karachi and want online orders", True),
    ("new_topic", "hi, my shop stock keeps running out", False),
    ("new_topic", "mera dukaan Okara mein hai aur uniform bechta hoon", False),
    ("new_topic", "can you build a website for my clinic", False),
]


def accuracy(label):
    rows = [(want, text, prev) for want, text, prev in SET if want == label]
    hits = sum(classify(text, PREV if prev else None).label == want for want, text, prev in rows)
    return hits, len(rows)


@pytest.mark.parametrize(
    ("label", "floor"),
    [
        ("greeting", 5),
        ("casual", 5),
        ("complaint", 3),
        ("correction", 4),
        ("continuation", 3),
        ("new_topic", 4),
    ],
)
def test_each_label_keeps_its_measured_floor(label, floor):
    hits, _ = accuracy(label)
    assert hits >= floor, f"{label}: {hits}"


def test_print_the_baseline(capsys):
    with capsys.disabled():
        for label in ("greeting", "casual", "complaint", "correction", "continuation", "new_topic"):
            hits, n = accuracy(label)
            print(f"\nINTENT {label}: {hits}/{n}", end="")
        print()
