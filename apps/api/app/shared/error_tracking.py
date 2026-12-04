"""Error tracking for the room agent (Sentry), inert unless `SENTRY_DSN` is set.

What leaves the server is the exception TYPE, the code location and the service name. Never a
message (it can quote a transcript line), a local variable, a breadcrumb, a request body, a header,
a user or an IP: `scrub` removes them in `before_send`, and the client is started without them.
Without the DSN, or without the `sentry-sdk` wheel, `init` does nothing and says so once.
"""

import logging
import os
from typing import Any

logger = logging.getLogger(__name__)

_DROP = ("request", "user", "breadcrumbs", "extra", "contexts", "server_name", "modules")


def scrub(event: dict[str, Any], hint: Any = None) -> dict[str, Any] | None:
    """The event with every free-text field removed; only types and code locations stay."""
    for key in _DROP:
        event.pop(key, None)
    event.pop("logentry", None)
    event.pop("message", None)
    for exc in (event.get("exception") or {}).get("values") or []:
        exc["value"] = ""  # the message can quote what a person said
        for frame in (exc.get("stacktrace") or {}).get("frames") or []:
            for key in ("vars", "pre_context", "context_line", "post_context"):
                frame.pop(key, None)
    return event


def init(service: str) -> bool:
    """Start error tracking for `service` when `SENTRY_DSN` is set. True when it is running."""
    dsn = os.environ.get("SENTRY_DSN", "").strip()
    if not dsn:
        return False
    try:
        import sentry_sdk
    except ImportError:
        logger.warning("error_tracking_unavailable reason=sentry_sdk_not_installed")
        return False
    sentry_sdk.init(
        dsn=dsn,
        environment=os.environ.get("SENTRY_ENVIRONMENT", "production"),
        send_default_pii=False,
        include_local_variables=False,
        max_breadcrumbs=0,
        traces_sample_rate=0.0,
        before_send=scrub,
    )
    sentry_sdk.set_tag("service", service)
    logger.info("error_tracking_started service=%s", service)
    return True
