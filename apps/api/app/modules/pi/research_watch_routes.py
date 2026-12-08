"""Staff view of the research watch: the topics, when it last ran and what it found.

Read-only. It never searches (a search costs credits and runs on the weekly schedule only) and
never reveals a key: it says only whether one is set.
"""

from typing import Any

from fastapi import APIRouter, Request

from app.modules.access.dependencies import Scope, Session
from app.modules.pi import research_watch, web_research
from app.modules.pi.configuration import settings_row
from app.modules.pi.service import require_pi

router = APIRouter(prefix="/pi/research-watch", tags=["pi-research-watch"])
PERMISSION = "pi.settings.manage"


@router.get("")
async def research_watch_view(request: Request, scope: Scope, session: Session) -> dict[str, Any]:
    await require_pi(session, scope, PERMISSION)
    row = await settings_row(session, scope)
    rules = row.response_rules
    state = await research_watch.load(session, scope.tenant_id)
    return {
        "enabled": research_watch.enabled(rules),
        "topics": research_watch.topics_of(rules),
        "custom_topics": bool((rules.get("brain") or {}).get("watch_topics")),
        "last_run": state.get("last_run"),
        "has_search_key": bool(web_research.providers(request.app.state.settings)),
        "findings": list(state.get("findings") or []),
    }
