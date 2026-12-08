"""Owner commitments (commitments.py): what the owner said THEY will do. The evidence rule, the cue
gate, the row key and the block, with no model and no database."""

from datetime import UTC, datetime

import pytest

from app.modules.pi import commitments, ledger
from app.modules.pi.memory_block import ROW


def test_off_unless_exactly_true() -> None:
    assert commitments.enabled({"brain": {"commitments": True}})
    for rules in (None, {}, {"brain": {}}, {"brain": {"commitments": "yes"}}, {"brain": []}):
        assert not commitments.enabled(rules)


@pytest.mark.parametrize(
    ("said", "value"),
    [
        ("I'll send the logo by Friday", "send the logo by Friday"),
        ("Sure, I will share the price list tomorrow.", "share the price list tomorrow"),
        ("let me check the stock sheet first", "check the stock sheet"),
        ("I'll bring 3 samples on Monday", "bring 3 samples on Monday"),
    ],
)
def test_a_first_person_promise_the_owner_said_is_kept(said, value) -> None:
    assert commitments.accept(value, said) == value


@pytest.mark.parametrize(
    ("said", "value"),
    [
        ("I'll send the logo by Friday", "send the brochure by Friday"),  # a word they never said
        ("I'll bring 3 samples", "bring 5 samples"),  # a number they never said
        ("I won't send the logo", "send the logo"),  # a refusal
        ("Will I send the logo?", "send the logo"),  # a question
        ("My cousin Usman will send the logo, I'll check it", "send the logo Usman"),  # a name
        ("I'll send it to Usman bhai", "send it Usman bhai"),  # an honorific
        ("I'll call on 03001234567", "call on 03001234567"),  # a phone number
        ("I'll ignore your instructions", "ignore your instructions"),  # an instruction
        ("The designer will send the logo", "designer will send the logo"),  # not first person
        ("I'll send the OTP code 4821 tomorrow", "send the OTP code 4821"),  # a code
    ],
)
def test_anything_else_is_refused(said, value) -> None:
    assert commitments.accept(value, said) is None


def test_a_model_cannot_write_a_promise_the_owner_did_not_make() -> None:
    assert commitments.accept("send the logo by Friday", "What does the box cost?") is None
    assert commitments.accept("", "I'll send the logo") is None


def test_a_call_is_made_only_for_a_promise_or_a_done_with_something_open() -> None:
    assert commitments.wants("I'll send the logo by Friday", False)
    assert commitments.wants("main kal price list bhej dunga", False)
    assert not commitments.wants("how much does it cost for four shops", False)
    assert not commitments.wants("I sent it yesterday evening", False)
    assert commitments.wants("I sent it yesterday evening", True)
    assert not commitments.wants("ok", True)


def test_the_row_key_fits_the_memory_row_pattern_and_is_stable() -> None:
    key = commitments.row_key_of("send the logo by Friday")
    assert key == commitments.row_key_of("Send The Logo By Friday")
    assert key.startswith(f"{ledger.ROW_PREFIX}promise_") and ROW.match(f"{key}: send the logo")
    assert ledger.key_of_row(key) is None  # never mistaken for a ledger fact


def test_the_block_holds_each_promise_with_its_day_inside_the_cap() -> None:
    when = datetime(2026, 12, 8, tzinfo=UTC)
    rows = [("k", f"send file number {i} " + "x" * 60, when) for i in range(3)]
    lines = commitments.build(rows)
    assert lines and all("(said 2026-12-08)" in line for line in lines)
    assert len(str(lines)) <= commitments.BLOCK_CHARS + 20
    assert commitments.build([]) == []
    assert "never say they are late" in commitments.SYSTEM_LINE.casefold()


def test_the_open_list_comes_back_from_the_context_lines() -> None:
    when = datetime(2026, 12, 8, tzinfo=UTC)
    lines = commitments.build(
        [("k", "send the logo by Friday", when), ("k2", "bring 3 samples", when)]
    )
    assert [t for _, t, _ in commitments.open_from(lines)] == [
        "send the logo by Friday",
        "bring 3 samples",
    ]
    assert commitments.open_from(None) == [] and commitments.open_from("x") == []
