"""Intent baseline: how often the one intent label is right on a hand-labelled set.

A measured floor, not a claim of accuracy: the set (in `evalkit/baselines.py`) is small and was
written after the classifier. Raise a floor when the labeller improves; a fall fails the build."""

import pytest

from app.modules.pi.evalkit import baselines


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
    hits, _ = baselines.intent_hits(label)
    assert hits >= floor, f"{label}: {hits}"
