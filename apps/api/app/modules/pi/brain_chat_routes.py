"""Staff clear or delete one pi chat (owner request 2026-12-11). See brain_chat_clear.py."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from app.modules.access.dependencies import Scope, Session
from app.modules.audit.service import record
from app.modules.pi.brain_chat_clear import clear_chat, delete_chat
from app.modules.pi.service import require_pi
from app.shared.errors import BusinessRuleViolation

router = APIRouter(prefix="/pi/chat-removal", tags=["pi-chat-removal"])


class ChatRemovalInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: bool = False  # nothing is removed unless this is exactly true


def _confirmed(data: ChatRemovalInput) -> None:
    if data.confirm is not True:
        raise BusinessRuleViolation("CONFIRMATION_REQUIRED", "Send confirm: true to continue", 422)


@router.post("/{conversation_id}/clear")
async def clear(
    conversation_id: UUID, data: ChatRemovalInput, scope: Scope, session: Session
) -> dict[str, Any]:
    """Delete every message of this chat and start it fresh. Cannot be undone."""
    await require_pi(session, scope, "pi.settings.manage")
    _confirmed(data)
    result = await clear_chat(session, scope, conversation_id)
    await record(
        session,
        "pi.chat_cleared",
        scope=scope,
        entity_type="pi_conversation",
        entity_id=conversation_id,
        details={"removed": result["removed"]},
    )
    await session.commit()
    return result


@router.post("/{conversation_id}/delete")
async def delete(
    conversation_id: UUID, data: ChatRemovalInput, scope: Scope, session: Session
) -> dict[str, Any]:
    """Delete this chat completely (messages and conversation). Cannot be undone."""
    await require_pi(session, scope, "pi.settings.manage")
    _confirmed(data)
    result = await delete_chat(session, scope, conversation_id)
    await record(
        session,
        "pi.chat_deleted",
        scope=scope,
        entity_type="pi_conversation",
        entity_id=conversation_id,
        details={"removed": result["removed"], "kept": result["kept"]},
    )
    await session.commit()
    return result
