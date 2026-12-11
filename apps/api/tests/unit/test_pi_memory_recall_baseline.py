"""Memory recall baseline: how often the lexical ranker puts the right record in the top 3.

The set lives in `evalkit/baselines.py` (one source for the stored numbers and these floors). The
paraphrase class, where a query shares NO word with its record, is weak by design of a lexical
ranker: that number is the evidence for or against adding semantic vectors. Raise a floor when the
ranker improves; a fall fails the build.
"""

import pytest

from app.modules.pi.evalkit import baselines


@pytest.mark.parametrize(
    ("cls", "floor3"),
    [("exact", 5), ("variant", 4), ("roman", 3), ("paraphrase", 2)],
)
def test_recall_in_the_top_three_does_not_fall(cls, floor3):
    _, hits3, _ = baselines.recall_rates(cls)
    assert hits3 >= floor3
