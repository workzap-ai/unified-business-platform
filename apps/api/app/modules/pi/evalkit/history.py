"""Stored evaluation results: every run of the free, deterministic suites, kept so a change in a
number can be traced to the commit that caused it.

* What runs: `intelligence.run()` (memory evidence, references, conversation voice, research) and
  `baselines.run()` (memory recall, turn intent, phone identity). No model call, no customer data:
  the cases are fixed, hand-written test sets.
* Where it is kept: one platform-wide row in `pi_platform_state` (key `eval:deterministic`), the
  newest MAX_RUNS runs, newest first. Platform-wide because the numbers describe pi's code, not any
  workspace.
* When: daily by the worker (`sweep_evaluations`), and on demand from the CLI.

Run from apps/api:  python -m app.modules.pi.evalkit.history   (prints, does not store)
"""

import asyncio
import json
import logging
import os
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.pi.evalkit import baselines, intelligence, meeting_extraction, memory_bench
from app.modules.pi_saas.models import PiPlatformState

logger = logging.getLogger(__name__)

KEY = "eval:deterministic"
MAX_RUNS = 30
# The commit the running code was built from, when the host tells us (Railway sets this one).
COMMIT_ENV = ("RAILWAY_GIT_COMMIT_SHA", "GIT_COMMIT_SHA")


def commit() -> str:
    for name in COMMIT_ENV:
        value = (os.environ.get(name) or "").strip()
        if value:
            return value[:12]
    return ""


def _compact(intel: dict[str, Any]) -> dict[str, Any]:
    """The intelligence numbers without the failure details (case text stays in the repo)."""
    return {
        area: {k: v for k, v in numbers.items() if k != "failures"}
        | {"failed_cases": len(numbers.get("failures") or [])}
        for area, numbers in intel.items()
    }


def run_all(now: datetime | None = None) -> dict[str, Any]:
    return {
        "at": (now or datetime.now(UTC)).isoformat(),
        "commit": commit(),
        "intelligence": _compact(intelligence.run()),
        "baselines": baselines.run(),
        "memory_bench": memory_bench.run(),
        "meeting_extraction": meeting_extraction.run(),
    }


async def load(session: AsyncSession) -> list[dict[str, Any]]:
    row = await session.get(PiPlatformState, KEY)
    runs = (row.value or {}).get("runs") if row is not None else None
    return [r for r in runs if isinstance(r, dict)] if isinstance(runs, list) else []


async def record(session: AsyncSession, result: dict[str, Any]) -> list[dict[str, Any]]:
    """Add one run (newest first, at most MAX_RUNS) and return the stored list."""
    runs = ([result] + await load(session))[:MAX_RUNS]
    value = {"runs": runs}
    await session.execute(
        insert(PiPlatformState)
        .values(key=KEY, value=value)
        .on_conflict_do_update(index_elements=["key"], set_={"value": value})
    )
    return runs


async def sweep_evaluations(ctx: dict[str, Any]) -> None:
    """Daily cron: run the free suites and store the numbers. Never raises.

    The name must be unique among the worker's jobs: arq names a cron after its function, and two
    jobs called `sweep` stop the worker from starting."""
    try:
        result = await asyncio.to_thread(run_all)  # CPU only: keep the worker loop free
        async with ctx["sessions"]() as session:
            await record(session, result)
            await session.commit()
        logger.info("pi_eval_recorded commit=%s", result["commit"] or "unknown")
    except Exception as error:  # noqa: BLE001 - a scheduled report must never stop the worker
        logger.warning("pi_eval_record_failed", extra={"error": type(error).__name__})


def main() -> None:
    print(json.dumps(run_all(), indent=2))


if __name__ == "__main__":
    main()
