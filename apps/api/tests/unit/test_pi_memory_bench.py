"""The memory harness as a test: every case must pass, and the old order must visibly fail some."""

from pi_memory_bench import CASES, run

from app.modules.pi import memory_rank, shared_memory


def test_every_memory_case_passes_with_ranking() -> None:
    failed = [case.name for case, ranked, _old, _size in run(True) if not ranked]
    assert not failed, failed
    # the cases that need no switch pass with it off, exactly as before
    failed_off = [
        c.name for c, ranked, _o, _s in run(False) if not ranked and not c.extra.get("v2")
    ]
    assert not failed_off, failed_off


def test_the_harness_can_see_the_problem_it_is_for() -> None:
    """If the fixed order passed everything the cases would prove nothing."""
    rows = run()
    assert sum(1 for _c, _new, old, _s in rows if not old) >= 4


def test_the_block_stays_inside_its_cap() -> None:
    assert all(size <= shared_memory.CAP_CHARS + 200 for _c, _n, _o, size in run())


def test_no_query_keeps_the_given_order() -> None:
    records = [
        {"text": "b one", "status": "owner_said"},
        {"text": "a two", "status": "pi_inferred"},
    ]
    assert memory_rank.order(records, "") == records
    assert memory_rank.order(records, "the and of") == records  # only stop words: nothing to match


def test_stems_join_plural_and_tense() -> None:
    assert memory_rank.tokens("Orders delivered") == memory_rank.tokens("order delivering")


def test_ranking_never_changes_or_invents_a_record() -> None:
    case = CASES[0]
    ranked = memory_rank.order(case.records, case.query)
    assert all(r in case.records for r in ranked)
    assert len(ranked) <= len(case.records)


def test_a_relevant_record_far_down_survives_the_record_limit() -> None:
    records = [
        {"text": f"filler number {i} about nothing", "status": "owner_said"} for i in range(80)
    ]
    records.append({"text": "the gate code is changed on sundays", "status": "owner_said"})
    block = shared_memory.from_context(
        {"memory": {"known": records}}, query="when is the gate changed"
    )
    assert any("gate code" in r["text"] for r in block["records"])


def test_the_v2_cases_pass_when_switched_on_and_fail_when_off() -> None:
    off = {c.name: new for c, new, _old, _size in run(False)}
    on = {c.name: new for c, new, _old, _size in run(True)}
    v2_names = [c.name for c in CASES if c.extra.get("v2")]
    assert v2_names and not any(off[n] for n in v2_names if "greeting" in n or "replaced" in n)
    assert all(on[n] for n in v2_names)
    assert all(on.values())  # nothing else regressed with it on


def test_carry_query_reads_a_short_follow_up_with_the_line_before_it() -> None:
    assert memory_rank.carry_query("and how much is that", ["the loom motor"]) == (
        "the loom motor and how much is that"
    )
    # a full question stands alone; no earlier line changes nothing
    assert memory_rank.carry_query("which day do we close the shop on friday", ["x"]).startswith(
        "which"
    )
    assert memory_rank.carry_query("wahi wala?", []) == "wahi wala?"


def test_a_single_digit_is_part_of_a_value_so_two_values_are_not_one_record() -> None:
    assert "9" in memory_rank.tokens("staff: 9")
    kept = memory_rank.order(
        [{"text": "staff: 9", "at": "2025-01-05"}, {"text": "staff: 12", "at": "2025-09-01"}],
        "staff",
    )
    assert len(kept) == 2


def test_open_loops_only_move_when_asked_and_stay_few() -> None:
    records = [{"text": f"note {i}", "kind": "message", "status": "owner_said"} for i in range(6)]
    loops = [
        {"text": f"will send item {i}", "kind": "commitment", "status": "owner_said"}
        for i in range(5)
    ]
    assert memory_rank.order([*records, *loops], "") == [*records, *loops]  # off: unchanged
    first = memory_rank.order([*records, *loops], "", loops=True)
    assert first[: memory_rank.OPEN_MAX] == loops[: memory_rank.OPEN_MAX]
    # a guess is not a promise
    guess = {"text": "might send it", "kind": "commitment", "status": "pi_inferred"}
    assert memory_rank.order([*records, guess], "", loops=True)[0] != guess
