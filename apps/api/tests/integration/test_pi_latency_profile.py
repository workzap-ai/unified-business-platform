"""Where the time goes in one brain-mode turn, with a stub model (so only pi's own work shows).

Run with `-s` to print the table: milliseconds per stage, SQL statements per turn and per stage,
and the prompt size. The assertions are budgets (a statement count and a prompt size) so a change
that adds round trips to the reply path fails here instead of showing up as a slow chat."""

import json
import logging
import os
from collections import Counter

import pytest
from sqlalchemy import event
from sqlalchemy.engine import Engine
from test_pi_brain_problems import adaptive, create, say, workspace
from test_pi_industry_context import turn_on
from test_pi_service_conversations import turn

from app.modules.pi import latency

pytestmark = pytest.mark.integration

# Budgets (T-103, audit P4). MEASURED 2026-12-07 on origin/main bcc3ca82 with the stub model, twice,
# disposable DB: 1014 and 1011 SQL statements for the five turns below (about 202 a turn) and a
# largest prompt of 100,014 characters (spec_guidance alone is 46,096). Each budget is the
# measurement plus about 10%: a change that adds round trips or grows the prompt past it must say so
# here, in the commit, on purpose. Wall time is not budgeted (it depends on the machine).
SQL_STATEMENT_BUDGET = 1120
PROMPT_CHARS_BUDGET = 110_000

OPENING = "Hi, I'm pi, an AI from Workzap."
MESSAGES = [
    "Hi",
    "I run a pharmacy with four branches and expiry stock is a problem",
    "Best-sellers run out in two shops and the cashiers come late on weekends",
    "It happens every week and we lose sales",
    "Mostly in Lahore, since last year",
]


SIZES: list[dict[str, int]] = []


def scripted_turn(context, n):
    SIZES.append({k: len(json.dumps(v, ensure_ascii=False)) for k, v in context.items()})
    if n == 2:
        return turn(
            reply=f"{OPENING} Noted: expiry stock. Anything else getting in the way?",
            language="en",
            problem_ops=[create("Expiry stock piles up", "Expiry stock is a problem.")],
        )
    return turn(reply="Noted. Anything else getting in the way?", language="en")


class Profile:
    def __init__(self) -> None:
        self.statements: Counter[str] = Counter()
        self.per_stage: Counter[str] = Counter()
        self.total = 0
        self.sequence: dict[int, list[str]] = {}

    def __call__(self, conn, cursor, statement, parameters, context, executemany):
        record = latency.current()
        if record is None:
            return
        self.total += 1
        active = record.get("_active") or ["(outside stages)"]
        self.per_stage[active[-1]] += 1
        words = statement.split()
        table = words[words.index("FROM") + 1] if "FROM" in words else " ".join(words[:3])
        self.statements[f"{words[0]} {table}"] += 1
        detail = " ".join(statement.split())[:230] if os.environ.get("PI_PROFILE_SQL") else table
        self.sequence.setdefault(id(record), []).append(f"{active[-1]:>22} {words[0]} {detail}")


async def test_profile_a_brain_turn(api, business_db, monkeypatch, caplog, capsys):
    prompts = adaptive(monkeypatch, scripted_turn)
    pi = await workspace(api, business_db)
    await turn_on(api)
    # The line is logged under "platform" (T-102). That logger does not propagate once the API has
    # configured it, so the capture handler goes on it directly.
    timing_logger = logging.getLogger("platform.pi.latency")
    timing_logger.setLevel(logging.INFO)
    timing_logger.addHandler(caplog.handler)
    profile = Profile()
    event.listen(Engine, "before_cursor_execute", profile)
    try:
        for i, text in enumerate(MESSAGES):
            await say(pi, text, f"lat-{i}")
    finally:
        event.remove(Engine, "before_cursor_execute", profile)
        timing_logger.removeHandler(caplog.handler)
    lines = [r for r in caplog.records if r.getMessage() == "pi turn timing"]
    assert len(lines) == len(MESSAGES)
    assert profile.total <= SQL_STATEMENT_BUDGET, (
        f"{profile.total} SQL statements for {len(MESSAGES)} turns, budget {SQL_STATEMENT_BUDGET}"
    )
    largest_prompt = max(r.prompt_chars for r in lines)
    assert largest_prompt <= PROMPT_CHARS_BUDGET, (
        f"largest prompt {largest_prompt} characters, budget {PROMPT_CHARS_BUDGET}"
    )
    with capsys.disabled():
        print()
        for r in lines:
            print(
                f"wall={r.wall_ms:7.1f}ms model_calls={r.model_calls} "
                f"prompt_chars={r.prompt_chars} stages={r.stages_ms}"
            )
        print(
            f"SQL statements, {len(lines)} turns: {profile.total} "
            f"({profile.total / len(lines):.1f}/turn)"
        )
        print("per stage:", dict(profile.per_stage.most_common()))
        print("top statements:", profile.statements.most_common(25))
        for text in prompts:
            if not text.startswith("{"):
                print("REWRITE ASKED:", text[:300])
        print(
            "context size by key (last turn):",
            dict(sorted(SIZES[-1].items(), key=lambda kv: -kv[1])[:12]),
        )
        if os.environ.get("PI_PROFILE_SEQUENCE"):
            print(chr(10).join(list(profile.sequence.values())[-1]))
    await pi.close()


async def test_settings_cache_gives_the_same_row_with_fewer_reads(api, business_db):
    """Inside a turn the settings come from memory; the values are the same ones a fresh read
    returns, and a commit makes the next call read again (so nothing stale survives it)."""
    from app.modules.pi.configuration import settings_cache_for_turn, settings_row

    pi = await workspace(api, business_db)
    scope = pi.scope()
    fresh = await settings_row(business_db, scope)
    expected = {
        k: dict(getattr(fresh, k)) for k in ("response_rules", "ai_config", "whatsapp_config")
    }
    reads: list[str] = []

    def count(conn, cursor, statement, *rest):
        if "pi_settings" in statement:
            reads.append(statement.split()[0])

    event.listen(Engine, "before_cursor_execute", count)
    try:
        async with settings_cache_for_turn(business_db):
            first = await settings_row(business_db, scope)
            for _ in range(6):
                assert await settings_row(business_db, scope) is first
            during = len(reads)
            await business_db.commit()
            again = await settings_row(business_db, scope)
            after_commit = len(reads) - during
        outside = len(reads)
        await settings_row(business_db, scope)
        outside = len(reads) - outside
    finally:
        event.remove(Engine, "before_cursor_execute", count)
    assert during == 2, reads  # one upsert and one select for the first call, none for six more
    assert after_commit == 2  # a commit ends the cache
    assert outside == 2  # outside the block every call reads, as before
    for k, v in expected.items():
        assert dict(getattr(again, k)) == v
    await pi.close()


async def test_seed_agents_inserts_only_what_is_missing(api, business_db):
    from sqlalchemy import select

    from app.modules.pi.configuration import seed_agents
    from app.modules.pi.models import AGENT_KEYS, PiAgent, PiAgentVersion

    pi = await workspace(api, business_db)
    scope = pi.scope()
    await seed_agents(business_db, scope)
    before = set(
        await business_db.scalars(select(PiAgent.id).where(PiAgent.tenant_id == scope.tenant_id))
    )
    versions = len(
        list(
            await business_db.scalars(
                select(PiAgentVersion.id).where(PiAgentVersion.tenant_id == scope.tenant_id)
            )
        )
    )
    writes: list[str] = []

    def spy(conn, cursor, statement, *rest):
        if statement.lstrip().startswith(("INSERT", "UPDATE")):
            writes.append(statement[:40])

    event.listen(Engine, "before_cursor_execute", spy)
    try:
        await seed_agents(business_db, scope)  # everything exists: no write at all
    finally:
        event.remove(Engine, "before_cursor_execute", spy)
    assert writes == []
    after = set(
        await business_db.scalars(select(PiAgent.id).where(PiAgent.tenant_id == scope.tenant_id))
    )
    assert after == before and len(after) >= len(AGENT_KEYS)
    new_versions = len(
        list(
            await business_db.scalars(
                select(PiAgentVersion.id).where(PiAgentVersion.tenant_id == scope.tenant_id)
            )
        )
    )
    assert new_versions == versions
    await pi.close()


async def test_a_turn_with_extra_model_calls_leaves_an_audit_event_with_the_reason(
    api, business_db, monkeypatch
):
    """The cause of slow replies must be readable in the database (live debugging)."""
    from sqlalchemy import select

    from app.modules.audit.models import AuditEvent
    from app.modules.pi import runtime

    adaptive(monkeypatch, scripted_turn)
    pi = await workspace(api, business_db)
    await say(pi, "Hi", "lat-x1")
    conversation = await pi.conversation()
    scope = pi.scope()

    latency.begin()
    latency.count("model_calls")
    await runtime.log_extra_model_calls(business_db, scope, conversation, "m1")
    assert not list(
        await business_db.scalars(
            select(AuditEvent).where(AuditEvent.action == "pi.turn.extra_model_calls")
        )
    )  # one model call: nothing is written

    latency.count("model_calls")
    latency.count("rewrites")
    latency.note("rewrite_reason", "the question must be the last sentence")
    await runtime.log_extra_model_calls(business_db, scope, conversation, "m2")
    [event_row] = (
        await business_db.scalars(
            select(AuditEvent).where(AuditEvent.action == "pi.turn.extra_model_calls")
        )
    ).all()
    assert event_row.details["model_calls"] == 2
    assert event_row.details["reason"] == "the question must be the last sentence"
    latency.emit(logging.getLogger("test"))
    await pi.close()
