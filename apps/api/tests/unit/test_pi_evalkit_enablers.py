import pytest

from app.modules.pi.evalkit import enablers


def test_wer_counts_word_errors_after_normalising():
    assert enablers.wer("meri dukan Lahore mein hai", "Meri dukan, lahore mein hai!") == 0.0
    assert enablers.wer(
        "meri dukan lahore mein hai", "meri dukan karachi mein hai"
    ) == pytest.approx(0.2)
    assert enablers.wer("", "anything") is None


def test_wer_works_on_urdu_script_and_counts_a_missing_word():
    ref = "میں نے ویڈیو ڈالی ہے"
    assert enablers.wer(ref, ref) == 0.0
    assert enablers.wer(ref, "میں نے ویڈیو ڈالی") == pytest.approx(0.2)


def test_cer_is_finer_than_wer_for_one_wrong_letter():
    assert enablers.cer("delivery", "delivary") == pytest.approx(1 / 8)
    assert enablers.wer("delivery", "delivary") == 1.0
    assert enablers.cer("", "x") is None


def test_wrong_script_rate_counts_hindi_and_russian_transcripts():
    lines = ["नहीं जबाब देने में लेट हो गया", "Большое.", "جواب میں دیر ہوتی ہے", "pi, meri dukan hai"]
    assert enablers.wrong_script_rate(lines) == 0.5
    assert enablers.wrong_script_rate([]) == 0.0
    assert enablers.wrong_script_rate(["1234 !!"]) == 0.0


def test_position_flip_rate():
    assert enablers.position_flip_rate([]) is None
    assert enablers.position_flip_rate([("a", "a"), ("b", "b")]) == 0.0
    assert enablers.position_flip_rate([("a", "b"), ("b", "b"), ("a", "a"), ("b", "a")]) == 0.5


def test_cost_per_resolution_is_higher_than_cost_per_contact():
    out = enablers.cost_per_resolution(50.0, 10, 7)
    assert out["per_contact"] == pytest.approx(5.0)
    assert out["per_resolution"] == pytest.approx(50 / 7)
    assert enablers.cost_per_resolution(5.0, 0, 0) == {"per_contact": None, "per_resolution": None}
