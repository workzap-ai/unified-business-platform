"""A meeting answer may only keep figures its cited lines contain (pi_meetings/grounding.py).

Golden cases: each row is (what the model wrote, the cited lines, whether the figures are backed).
They are the regression gate for this check; add a row whenever a live meeting shows a miss.
"""

import pytest

from app.modules.pi_meetings import grounding, qa
from app.modules.pi_meetings.insight_rules import Segment, validate

GOLDEN = [
    ("They sell 40 items a day", ["we sell about 40 items every day"], True),
    ("They sell 400 items a day", ["we sell about 40 items every day"], False),
    ("The order is 5,000 pieces", ["order of 5000 pieces please"], True),
    ("Delivery is on the 15th", ["delivery by the 15th of March"], True),
    ("Delivery is on the 16th", ["delivery by the 15th of March"], False),
    ("They have two shops", ["we have two shops in Lahore"], True),  # no figure: nothing to check
    ("وہ ۴۰ چیزیں بیچتے ہیں", ["hum 40 cheezein bechte hain"], True),  # Urdu digits equal 0-9
    ("A call at 3 pm", ["let us talk at 4 pm"], False),
    ("Zero returns", ["there were 0 returns"], True),
]


@pytest.mark.parametrize(("text", "lines", "backed"), GOLDEN)
def test_golden_figures(text, lines, backed):
    assert grounding.supported(text, lines) is backed


def test_the_missing_figures_are_named():
    assert grounding.unsupported_figures("40 and 75 and 9", ["40 here", "9 there"]) == ["75"]


def test_a_leading_zero_or_a_separator_does_not_make_a_new_figure():
    assert grounding.figures("0311 and 3,000 and 3.000") == ["311", "3000"]


class FakeManager:
    def __init__(self, answer: qa.ModelAnswer) -> None:
        self.answer = answer

    async def complete_structured(self, *args, **kwargs):
        class Result:
            value = self.answer

        return Result()


LINES = [
    qa.Line(0, "we sell about 40 items every day", "A", "customer"),
    qa.Line(1, "delivery should reach Lahore", "B", "staff"),
]


async def ask(answer: qa.ModelAnswer, *, check: bool):
    return await qa.ask(
        FakeManager(answer),
        None,
        "how many items a day?",
        LINES,
        partial=False,
        check_figures=check,
    )


async def test_an_invented_figure_is_not_offered_when_the_check_is_on():
    wrong = qa.ModelAnswer(found=True, answer="The customer sells 400 items a day.", refs=[0])
    assert (await ask(wrong, check=True)).found is False
    # off by default: today's behaviour is unchanged
    assert (await ask(wrong, check=False)).found is True


async def test_a_backed_figure_is_still_answered_with_its_source():
    right = qa.ModelAnswer(found=True, answer="The customer sells 40 items a day.", refs=[0])
    got = await ask(right, check=True)
    assert got.found and [s.ordinal for s in got.sources] == [0]


async def test_a_figure_taken_from_a_line_that_was_not_cited_is_not_backed():
    lines = [qa.Line(0, "we sell 40 items", "A", "customer"), qa.Line(1, "price 75", "B", "staff")]
    answer = qa.ModelAnswer(found=True, answer="40 items at 75.", refs=[0])
    got = await qa.ask(FakeManager(answer), None, "q?", lines, partial=False, check_figures=True)
    assert got.found is False


SEGMENTS = [
    Segment(0, "we need 40 boxes by Friday", "Speaker 1"),
    Segment(1, "ok, I will send the list", "Speaker 2"),
]


def test_a_stated_insight_with_a_figure_the_words_lack_becomes_inferred():
    wrong = {"kind": "action", "basis": "stated", "text": "send 400 boxes", "segment_refs": [0]}
    kept, dropped = validate([wrong], SEGMENTS, ["Speaker 1"], check_figures=True)
    assert dropped == [] and kept[0].basis == "inferred"
    kept, _ = validate([wrong], SEGMENTS, ["Speaker 1"])  # off: as before
    assert kept[0].basis == "stated"


def test_a_stated_insight_with_a_backed_figure_stays_stated():
    right = {"kind": "action", "basis": "stated", "text": "send 40 boxes", "segment_refs": [0]}
    kept, _ = validate([right], SEGMENTS, ["Speaker 1"], check_figures=True)
    assert kept[0].basis == "stated"


def test_an_inferred_insight_is_never_inflated_by_the_check():
    inferred = {"kind": "risk", "basis": "inferred", "text": "may lose 90 customers"}
    kept, _ = validate([inferred], SEGMENTS, ["Speaker 1"], check_figures=True)
    assert kept[0].basis == "inferred"


def test_the_flag_is_a_validated_boolean_in_the_workspace_policy():
    from app.modules.pi import policy

    source = open(policy.__file__, encoding="utf-8").read()
    assert source.count("meeting_ground_figures") >= 2
