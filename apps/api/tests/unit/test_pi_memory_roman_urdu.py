"""Roman Urdu spellings meet in memory ranking (research 2026-12-01: lexical matching is what
Roman Urdu breaks, because it has no fixed spelling)."""

import pytest

from app.modules.pi import memory_rank


@pytest.mark.parametrize(
    "a, b",
    [
        ("dukaan", "dukan"),
        ("kapray", "kapre"),
        ("zaroorat", "zarurat"),
        ("khaana", "khana"),
        ("deliveryy", "delivery"),
        ("orders", "order"),
    ],
)
def test_spellings_of_one_word_fold_together(a, b) -> None:
    assert memory_rank.tokens(a) == memory_rank.tokens(b)


def test_urdu_script_and_numbers_are_left_alone() -> None:
    assert memory_rank.fold("دکان") == "دکان" and memory_rank.fold("2025") == "2025"


def test_the_fact_spelled_differently_is_ranked_first() -> None:
    records = [
        {"source": "messages", "kind": "message", "status": "owner_said", "text": t, "at": ""}
        for t in (
            "the generator runs when the power goes",
            "meri kapron ki dukaan Lahore mein hai",
            "tea and biscuits are given to every guest",
        )
    ]
    top = memory_rank.order(records, "aap ki dukan kahan hai")[0]
    assert "dukaan" in top["text"]
