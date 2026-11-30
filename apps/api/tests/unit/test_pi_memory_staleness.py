"""Memory v2: a newer value of a fact the owner said replaces the older one, a pi guess never does,
corrections are not compared with each other, and a record older than a year is flagged old
(audit 2026-11-30, item 6, corrected after the rule-auditor). Records have the shape
context_memory.known_records gives them. Nothing is dropped; v1 is unchanged."""

from datetime import date

from app.modules.pi import shared_memory
from app.modules.pi.shared_memory import _mark_old, _mark_replaced


def fact(key: str, value: str, when: str, status: str = "owner_said") -> dict:
    return {
        "source": "facts",
        "kind": key,
        "status": status,
        "text": f"{key}: {value}",
        "when": when,
    }


def correction(ref: str, field: str, now: str, before: str, when: str) -> dict:
    return {
        "source": "corrections",
        "kind": "correction",
        "status": "confirmed",
        "text": f"{ref} {field}: {now} (before: {before})",
        "when": when,
    }


def test_a_newer_value_the_owner_gave_replaces_the_older_one() -> None:
    old = fact("staff", "5", "2026-03-01")
    new = fact("staff", "8", "2026-10-01", status="confirmed")
    _mark_replaced([old, new])
    assert old.get("replaced") is True and not new.get("replaced")


def test_a_pi_guess_never_replaces_what_the_owner_said() -> None:
    said = fact("staff", "5", "2026-03-01")
    guess = fact("staff", "maybe 10", "2026-10-01", status="pi_inferred")
    _mark_replaced([said, guess])
    assert not said.get("replaced") and not guess.get("replaced")


def test_corrections_about_different_fields_do_not_replace_each_other() -> None:
    """Found by the rule-auditor: every correction has kind 'correction', so the old per-kind
    comparison marked an older correction of another field as replaced."""
    a = correction("P1", "since", "two years", "one year", "2026-03-01")
    b = correction("P2", "cost", "50k a month", "20k", "2026-10-01")
    _mark_replaced([a, b])
    assert not a.get("replaced") and not b.get("replaced")


def test_other_kinds_are_left_alone() -> None:
    staff = fact("staff", "5", "2026-01-01")
    city = fact("city", "Lahore", "2026-09-01")
    _mark_replaced([staff, city])
    assert not staff.get("replaced") and not city.get("replaced")


def test_a_record_older_than_a_year_is_flagged_old_and_kept() -> None:
    old = fact("goal", "a website", "2025-06-01")
    new = fact("orders", "40 a day", "2026-11-01")
    undated = {"source": "facts", "kind": "x", "status": "", "text": "no date"}
    out = [old, new, undated]
    _mark_old(out, date(2026, 11, 30))
    assert old.get("old") is True
    assert not new.get("old") and not undated.get("old")
    assert len(out) == 3


def test_a_replaced_record_is_not_also_called_old() -> None:
    r = fact("staff", "3", "2024-01-01")
    r["replaced"] = True
    _mark_old([r], date(2026, 11, 30))
    assert not r.get("old")


def test_v1_adds_no_flags() -> None:
    records = [
        {
            "source": "facts",
            "kind": "staff",
            "status": "owner_said",
            "text": "staff: 5",
            "at": "2024-01-01",
        },
        {
            "source": "facts",
            "kind": "staff",
            "status": "confirmed",
            "text": "staff: 8",
            "at": "2026-10-01",
        },
    ]
    out = shared_memory._compact(records, v2=False)
    assert not any("replaced" in r or "old" in r for r in out)
    v2 = shared_memory._compact(records, v2=True)
    assert any(r.get("replaced") for r in v2)


def test_the_old_rule_is_only_sent_when_a_record_is_old() -> None:
    plain = {"records": [fact("staff", "5", "2026-10-01")]}
    with_old = {"records": [{**fact("goal", "a website", "2024-01-01"), "old": True}]}
    assert shared_memory.OLD_RULE not in shared_memory.system_line(plain)
    line = shared_memory.system_line(with_old)
    assert shared_memory.OLD_RULE in line
    # one question at most, last, never twice: the rule can never ask for a second question
    assert "one question" in line and "last sentence" in line and "never ask about it twice" in line
    assert shared_memory.system_line({}) == ""
