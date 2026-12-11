"""A stored evaluation run carries the time, the commit and every number, and no case text."""

import json

from app.modules.pi.evalkit import history


def test_a_run_has_both_suites_and_no_failure_details(monkeypatch):
    monkeypatch.setenv("RAILWAY_GIT_COMMIT_SHA", "abcdef1234567890")
    run = history.run_all()
    assert run["commit"] == "abcdef123456"
    assert set(run["intelligence"]) == {"memory", "reference", "conversation", "research"}
    assert all("failures" not in area for area in run["intelligence"].values())
    assert run["baselines"]["memory_recall"]["paraphrase"]["cases"] == 8
    assert run["baselines"]["phone_identity"]["local"]["hits"] == 0  # the known gap, recorded
    json.dumps(run)  # it must be storable as JSON


def test_no_commit_is_recorded_as_empty_not_invented(monkeypatch):
    for name in history.COMMIT_ENV:
        monkeypatch.delenv(name, raising=False)
    assert history.commit() == ""
