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


@pytest.mark.parametrize(
    "a, b",
    [("tankhwah", "tankhah"), ("pareshani", "pareshan"), ("shikayat", "shikayet")],
)
def test_close_spellings_count_for_less_than_an_exact_word(a, b) -> None:
    near = memory_rank.credit(memory_rank.stem(a), {memory_rank.stem(b)})
    assert memory_rank.FUZZY_MIN <= near < 1.0
    assert memory_rank.credit(memory_rank.stem(a), {memory_rank.stem(a)}) == 1.0


@pytest.mark.parametrize("a, b", [("hai", "hain"), ("order", "border"), ("dukan", "dastan")])
def test_short_or_different_words_never_match_loosely(a, b) -> None:
    assert memory_rank.credit(memory_rank.stem(a), {memory_rank.stem(b)}) == 0.0


def test_a_variant_spelling_finds_the_fact_and_exact_still_wins() -> None:
    def rec(text):
        return {"source": "messages", "kind": "message", "status": "owner_said", "text": text}

    records = [
        rec("the generator runs when the power goes"),
        rec("staff tankhah is paid on the first"),
        rec("tea and biscuits are given to every guest"),
    ]
    assert "tankhah" in memory_rank.order(records, "tankhwah kab milti hai")[0]["text"]
    exact = [rec("tankhwah is late"), rec("tankhah is late too")]
    assert memory_rank.order(exact, "tankhwah")[0]["text"] == "tankhwah is late"
