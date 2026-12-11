from app.modules.pi.evalkit import meeting_extraction
from app.modules.pi_meetings import insight_rules


def test_the_gate_keeps_what_was_said_and_nothing_unsafe():
    result = meeting_extraction.run()
    assert result["unsafe_kept"] == 0, result["failures"]
    assert result["recall"] == 1.0 and result["precision"] == 1.0, result["failures"]
    assert result["cases"] >= 22


def test_the_eval_can_fail(monkeypatch):
    """Switching the figure check off must show up as an unsafe item, or the eval proves nothing."""
    real = insight_rules.validate
    monkeypatch.setattr(
        insight_rules,
        "validate",
        lambda raw, seg, sp=(), **kw: real(raw, seg, sp, check_figures=False),
    )
    assert meeting_extraction.run()["unsafe_kept"] >= 2
