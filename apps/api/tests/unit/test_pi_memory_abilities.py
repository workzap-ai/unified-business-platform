"""Memory benchmark floors (LongMemEval-style abilities). A fall fails the build; raise a floor
when the ranker improves. Temporal and update are low on purpose: they are the measured evidence
for giving facts a time span (docs/pi-saas/pi-eval-baselines.md)."""

import pytest

from app.modules.pi.evalkit import memory_bench


@pytest.mark.parametrize(
    ("ability", "floor"),
    [("single", 9), ("multi", 8), ("temporal", 3), ("update", 3), ("abstain", 8)],
)
def test_memory_bench_does_not_fall(ability, floor):
    assert memory_bench.run()[ability]["hits"] >= floor


def test_every_case_points_at_a_real_record():
    ids = {rid for rid, *_ in memory_bench.RECORDS}
    wanted = (
        [w for _, w in memory_bench.SINGLE]
        + [x for _, ws in memory_bench.MULTI for x in ws]
        + [w for _, w in memory_bench.TEMPORAL]
        + [w for _, w in memory_bench.UPDATE]
    )
    assert set(wanted) <= ids


def test_an_ambiguous_word_does_not_bridge_two_concepts():
    # "team" in "cricket team" once met the staff concept: pi would claim to remember something
    assert not memory_bench.matches_anything("which cricket team do they support")
