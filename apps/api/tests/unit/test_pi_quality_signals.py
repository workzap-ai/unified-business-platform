"""Quality signals: read-only counts of a turn's corrections, repeated questions and refused facts.

They are logged with the turn so a person can see how often pi is corrected or repeats itself.
Nothing reads them back into a reply or into learning.
"""

import logging

import pytest

from app.modules.pi import latency, ledger


@pytest.fixture(autouse=True)
def _clean_turn():
    latency._turn.set(None)
    yield
    latency._turn.set(None)


def _emitted(caplog: pytest.LogCaptureFixture) -> dict:
    logger = logging.getLogger("test.quality")
    with caplog.at_level(logging.INFO, logger="test.quality"):
        latency.emit(logger, conversation="c1")
    record = next(r for r in caplog.records if r.name == "test.quality")
    return record.quality  # type: ignore[attr-defined]


def test_signals_are_counted_per_turn_and_logged_without_the_prefix(caplog) -> None:
    latency.begin()
    latency.quality("correction")
    latency.quality("repeated_question")
    latency.quality("repeated_question")
    assert _emitted(caplog) == {"correction": 1, "repeated_question": 2}


def test_a_turn_with_no_signal_logs_an_empty_dict(caplog) -> None:
    latency.begin()
    assert _emitted(caplog) == {}


def test_outside_a_turn_a_signal_is_a_no_op() -> None:
    latency.quality("correction")  # no turn open: must not raise
    assert latency.summary() is None


def test_signals_do_not_change_the_stored_summary_shape() -> None:
    latency.begin()
    latency.quality("correction")
    summary = latency.summary()
    assert summary is not None
    assert "quality" not in summary and not any(k.startswith("q_") for k in summary)


def test_a_refused_fact_is_counted_and_an_accepted_one_is_not(caplog) -> None:
    latency.begin()
    found = [
        ledger.StatedFact(key="shops", value="3 shops"),
        ledger.StatedFact(key="pos_tool", value="Shopify"),  # not in the owner's words
    ]
    kept = ledger.accepted(found, "I have 3 shops in Lahore")
    assert kept == {"shops": "3 shops"}
    assert _emitted(caplog) == {"ledger_rejected": 1}


def test_the_quality_counts_reach_the_json_log_line() -> None:
    import json

    from app.core.logging import JsonFormatter

    record = logging.LogRecord("platform", logging.INFO, __file__, 1, "pi turn timing", None, None)
    record.quality = {"correction": 1, "repeated_question": 2}  # type: ignore[attr-defined]
    assert json.loads(JsonFormatter().format(record))["quality"] == {
        "correction": 1,
        "repeated_question": 2,
    }
    record.quality = {"correction": "Mohammed Ali"}  # type: ignore[attr-defined]
    assert "quality" not in json.loads(JsonFormatter().format(record))  # text is never logged
