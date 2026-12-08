"""The "Still open" digest block: off by default, plain lines, no pressure, nothing invented."""

import pytest

from app.modules.pi_saas import digests, still_open


@pytest.mark.parametrize(
    "rules", [None, {}, {"brain": {}}, {"brain": {"proactive_digest": "true"}}, {"brain": []}]
)
def test_it_is_off_unless_the_flag_is_exactly_true(rules) -> None:
    assert still_open.enabled(rules) is False


def test_it_is_on_only_for_true() -> None:
    assert still_open.enabled({"brain": {"proactive_digest": True}}) is True


def test_nothing_to_say_adds_no_line() -> None:
    assert still_open.lines(None) == [] and still_open.lines({}) == []


def test_promises_and_waits_become_plain_lines() -> None:
    block = {
        "promises": {
            "count": 5,
            "items": [
                {"text": "send the logo by Friday", "days": 6},
                {"text": "pay the deposit", "days": 4},
            ],
        },
        "stuck": {
            "staff_questions": {"count": 2, "oldest_days": 5},
            "handoffs": {"count": 1, "oldest_days": 3},
        },
    }
    out = still_open.lines(block)
    assert out[0] == "Still open from your customers (5):"
    assert "- send the logo by Friday (said 6 days ago)" in out
    assert "- and 3 more" in out
    assert out[-1] == (
        "Waiting longer than usual: 2 questions for you (oldest 5 days), "
        "1 hand-offs to your team (oldest 3 days)."
    )
    joined = " ".join(out).lower()
    assert not any(w in joined for w in ("late", "overdue", "last chance", "urgent"))


def test_the_digest_text_is_unchanged_without_the_block() -> None:
    from datetime import date

    metrics = {
        "customers_who_messaged": 1,
        "pi_replies": 1,
        "team_replies": 0,
        "new_customers": 0,
        "enquiries": 0,
        "bookings": 0,
        "handed_to_team": 0,
        "payments_received": {},
        "waiting_now": {"replies_to_approve": 0, "questions_for_you": 0, "payments_to_check": 0},
    }
    plain = digests.digest_text("Noor", date(2026, 10, 5), metrics)
    with_block = digests.digest_text(
        "Noor",
        date(2026, 10, 5),
        {
            **metrics,
            "still_open": {"promises": {"count": 1, "items": [{"text": "x y", "days": 4}]}},
        },
    )
    assert with_block.startswith(plain) and "Still open" in with_block and "Still open" not in plain
