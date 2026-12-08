import json
import logging
from datetime import UTC, datetime

# Metadata that may be attached via `extra=`. Values must be identifiers, counts or
# enumerations: never payloads, headers, prompts, secrets or exception text.
ALLOWED_FIELDS = (
    "request_id",
    "correlation_id",
    "trace_id",
    "status_code",
    "error_kind",
    "duration_ms",
    "tenant_id",
    "environment_id",
    "job_id",
    "provider",
    "model",
    "alias",
    "purpose",
    "status",
    "latency_ms",
    "fallback",
    "attempt",
    "error_kind",
    "integration_id",
    "integration_key",
    "operation",
    "webhook_event_id",
    "conversation_id",
    "agent",
    "tool",
    # Per-turn timing for pi replies (app.modules.pi.latency.emit): ids, counts and milliseconds.
    "message_id",
    "replied",
    "wall_ms",
    "model_calls",
    "prompt_chars",
    "rewrites",
)

# Dict-valued fields that are logged as objects, only when every key is a string and every value
# a number (stage name -> milliseconds). Anything else is dropped, never stringified.
NUMERIC_MAP_FIELDS = ("stages_ms", "quality")  # quality: signal name -> count (latency.py)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        # Allowlisted fields only: never serialize payloads, headers or exception text.
        payload: dict[str, object] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "event": record.getMessage(),
        }
        for key in ALLOWED_FIELDS:
            value = getattr(record, key, None)
            if isinstance(value, (str, int, float, bool)):
                payload[key] = value
            elif value is not None:
                payload[key] = str(value)
        for key in NUMERIC_MAP_FIELDS:
            mapping = getattr(record, key, None)
            if isinstance(mapping, dict) and all(
                isinstance(k, str) and isinstance(v, int | float) and not isinstance(v, bool)
                for k, v in mapping.items()
            ):
                payload[key] = mapping
        return json.dumps(payload)


def configure_logging(level: str) -> None:
    logger = logging.getLogger("platform")
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logger.handlers = [handler]
    logger.setLevel(level)
    logger.propagate = False
