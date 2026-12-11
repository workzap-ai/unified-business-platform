"""Every worker job and cron has its own name. arq names a cron after its function, so two
functions called `sweep` (in different modules) give two jobs with one name and the worker does
not start (2026-12-11: the container health check failed in CI for exactly this)."""

from collections import Counter

from app.worker import WorkerSettings


def test_cron_names_are_unique():
    names = [job.name for job in WorkerSettings.cron_jobs]
    assert [n for n, k in Counter(names).items() if k > 1] == []


def test_function_names_are_unique():
    names = [getattr(f, "name", None) or f.__qualname__ for f in WorkerSettings.functions]
    assert [n for n, k in Counter(names).items() if k > 1] == []
