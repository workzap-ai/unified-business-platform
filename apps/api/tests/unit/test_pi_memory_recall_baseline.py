"""Memory recall baseline: how often the ranker puts the right record first and in the top 3.

The set lives in `evalkit/baselines.py` (one source for the stored numbers and these floors). The
paraphrase and held-out classes share no word with their record and are found only through the
concept lexicon (`memory_concepts.py`). Raise a floor when the ranker improves; a fall fails the
build.
"""

import pytest

from app.modules.pi import memory_rank
from app.modules.pi.evalkit import baselines


@pytest.mark.parametrize(
    ("cls", "floor1", "floor3"),
    [
        ("exact", 5, 5),
        ("variant", 4, 4),
        ("roman", 3, 3),
        ("paraphrase", 8, 8),
        ("heldout", 11, 12),
    ],
)
def test_recall_does_not_fall(cls, floor1, floor3):
    hits1, hits3, _ = baselines.recall_rates(cls)
    assert hits1 >= floor1
    assert hits3 >= floor3


def test_a_shared_concept_counts_less_than_a_shared_word():
    rows = [
        {"text": "Pays vendors on Friday", "status": "owner_said", "id": "word"},
        {"text": "Pays suppliers on Friday", "status": "owner_said", "id": "concept"},
    ]
    assert [r["id"] for r in memory_rank.order(rows, "vendors")] == ["word", "concept"]
    assert [r["id"] for r in memory_rank.order(list(reversed(rows)), "vendors")][0] == "word"


def test_plural_and_short_forms_meet_their_concept():
    vocabulary = set(memory_rank.tokens("Prefers calls after 6 pm"))
    assert memory_rank.meaning_credit(memory_rank.stem("phone"), vocabulary) == memory_rank.CONCEPT
    shortage = set(memory_rank.tokens("frequent shortages"))
    assert memory_rank.meaning_credit(memory_rank.stem("finish"), shortage) == memory_rank.CONCEPT


def test_a_word_outside_every_concept_earns_nothing_by_meaning():
    vocabulary = set(memory_rank.tokens("Sells school uniforms"))
    assert memory_rank.meaning_credit("weather", vocabulary) == 0.0
