"""T-102 (audit P1): the per-turn "pi turn timing" line must reach the JSON logs, from the worker.

Before: `configure_logging` ran only in the API lifespan, the worker never called it, pi's logger
was not under the `platform` logger that owns the JSON handler, and the timing fields were not in
the allowlist, so the line was dropped or flattened.
"""

import json
import logging
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.core.logging import JsonFormatter, configure_logging
from app.modules.pi import latency


@pytest.fixture(autouse=True)
def _restore_platform_logger():
    platform = logging.getLogger("platform")
    saved = (platform.handlers[:], platform.level, platform.propagate)
    yield
    platform.handlers, platform.level, platform.propagate = saved
    latency._turn.set(None)


def _timed_turn() -> None:
    latency.begin()
    with latency.stage("model_reply"):
        pass
    latency.count("model_calls")
    latency.note("rewrite_reason", "FREE TEXT THAT MUST NOT BE LOGGED")


def test_timing_line_is_emitted_as_json_with_numeric_fields(capsys):
    configure_logging("INFO")
    _timed_turn()
    latency.emit(
        logging.getLogger("platform.pi.latency"),
        conversation_id="c1",
        message_id="m1",
        replied=True,
    )
    line = capsys.readouterr().err.strip().splitlines()[-1]
    payload = json.loads(line)
    assert payload["event"] == "pi turn timing"
    assert payload["conversation_id"] == "c1"
    assert payload["message_id"] == "m1"
    assert payload["replied"] is True
    assert payload["model_calls"] == 1
    assert isinstance(payload["wall_ms"], int | float)
    assert isinstance(payload["stages_ms"], dict)
    assert "model_reply" in payload["stages_ms"]
    assert "FREE TEXT" not in line  # notes carry free text and stay out of the logs


def test_formatter_drops_non_numeric_dict_values():
    record = logging.LogRecord("platform", logging.INFO, "", 1, "x", (), None)
    record.stages_ms = {"a": 1.5, "b": "secret text"}
    payload = json.loads(JsonFormatter().format(record))
    assert "stages_ms" not in payload


@pytest.mark.asyncio
async def test_worker_startup_configures_json_logging(monkeypatch):
    from app.core.config import get_settings

    # Importing the worker builds its Redis settings, which need these two (dummy, never used).
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@127.0.0.1:1/none")
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:1/0")
    get_settings.cache_clear()
    try:
        import app.worker as worker
    finally:
        get_settings.cache_clear()

    monkeypatch.setattr(worker, "get_settings", lambda: MagicMock(log_level="INFO"))
    monkeypatch.setattr(worker, "create_engine", MagicMock())
    monkeypatch.setattr(worker, "async_sessionmaker", MagicMock())
    monkeypatch.setattr(worker, "on_job_start", AsyncMock())
    platform = logging.getLogger("platform")
    platform.handlers = []
    await worker.startup({})
    assert any(isinstance(h.formatter, JsonFormatter) for h in platform.handlers)


@pytest.mark.asyncio
async def test_worker_and_api_start_error_tracking_by_service_name(monkeypatch, settings):
    """T-111 (audit S9): both processes ask for error tracking, which stays off without a DSN."""
    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.shared import error_tracking

    started: list[str] = []
    monkeypatch.setattr(error_tracking, "init", lambda service: started.append(service) or False)
    with TestClient(create_app(settings)):
        pass
    assert started == ["pi-api"]

    from app.core.config import get_settings

    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@127.0.0.1:1/none")
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:1/0")
    get_settings.cache_clear()
    try:
        import app.worker as worker
    finally:
        get_settings.cache_clear()
    monkeypatch.setattr(worker, "get_settings", lambda: MagicMock(log_level="INFO"))
    monkeypatch.setattr(worker, "create_engine", MagicMock())
    monkeypatch.setattr(worker, "async_sessionmaker", MagicMock())
    monkeypatch.setattr(worker, "on_job_start", AsyncMock())
    await worker.startup({})
    assert started == ["pi-api", "pi-worker"]


def test_no_event_is_sent_without_a_dsn(monkeypatch):
    import sys

    from app.shared import error_tracking

    monkeypatch.delenv("SENTRY_DSN", raising=False)
    monkeypatch.delitem(sys.modules, "sentry_sdk", raising=False)
    assert error_tracking.init("pi-api") is False
    assert "sentry_sdk" not in sys.modules  # not even imported
