"""Error tracking sends types and code locations only, and does nothing without a DSN."""

from app.shared import error_tracking


def test_scrub_keeps_the_type_and_drops_every_free_text_field() -> None:
    event = {
        "message": "customer said my card is 4111",
        "logentry": {"message": "heard: my number is 0300"},
        "request": {"data": "secret"},
        "user": {"ip_address": "1.2.3.4"},
        "breadcrumbs": {"values": [{"message": "room_heard hello"}]},
        "extra": {"line": "words"},
        "exception": {
            "values": [
                {
                    "type": "ValueError",
                    "value": "bad line: I want to pay Ahmed 5000",
                    "stacktrace": {
                        "frames": [
                            {
                                "filename": "room_speech.py",
                                "lineno": 10,
                                "vars": {"heard": "words"},
                                "context_line": "x = heard",
                            }
                        ]
                    },
                }
            ]
        },
    }
    out = error_tracking.scrub(event)
    assert out is not None
    for key in ("message", "logentry", "request", "user", "breadcrumbs", "extra"):
        assert key not in out
    exc = out["exception"]["values"][0]
    assert exc["type"] == "ValueError" and exc["value"] == ""
    frame = exc["stacktrace"]["frames"][0]
    assert frame == {"filename": "room_speech.py", "lineno": 10}


def test_without_a_dsn_nothing_starts(monkeypatch) -> None:
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    assert error_tracking.init("pi-room-agent") is False
