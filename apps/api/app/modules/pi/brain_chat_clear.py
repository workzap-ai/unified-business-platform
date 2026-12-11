"""Clear or delete one pi chat (owner request 2026-12-11).

Two actions, both for ONE conversation and both permanent:

* `clear_chat`: every message of the chat is deleted (the rows, not only the words) and the chat
  goes back to a fresh start (no summary, no brief, no flow state). The conversation itself, the
  customer's memory notes, noted problems, boxes, tags and notes stay.
* `delete_chat`: `clear_chat`, then the conversation row and what hangs on it (handoffs, pending
  actions, staff requests, notes, tags, offer log) are deleted too. Memory notes and problems of
  the customer stay (use `brain_erase.erase_customer` for those). Quotes, solution documents and
  payments are business records: they stay, only their link to this chat is cleared.

Every reference to a message or conversation is a RESTRICT foreign key, so the order below matters.
"""

from typing import Any
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.pi.box_models import PiOfferLog
from app.modules.pi.brain_docs_models import PiBrainDocument, PiBrainPayment
from app.modules.pi.experience_models import PiExperience
from app.modules.pi.learning_models import PiLearningExample, PiReplyAudit
from app.modules.pi.models import (
    PiAgentRun,
    PiConversation,
    PiHandoff,
    PiMessage,
    PiPendingAction,
    PiToolCall,
)
from app.modules.pi.open_item_models import PiOpenItem
from app.modules.pi.quarantine_models import PiQuarantine
from app.modules.pi.think_models import PiHypothesis, PiMoveLog
from app.modules.pi_saas.models import PiConversationNote, PiConversationTag, PiStaffRequest
from app.shared.errors import ResourceNotFound
from app.shared.scope import WorkspaceScope


def _n(result: Any) -> int:
    return int(getattr(result, "rowcount", 0) or 0)


async def _conversation(
    session: AsyncSession, scope: WorkspaceScope, conversation_id: UUID
) -> PiConversation:
    row = await session.scalar(
        select(PiConversation).where(
            PiConversation.tenant_id == scope.tenant_id,
            PiConversation.environment_id == scope.environment_id,
            PiConversation.id == conversation_id,
        )
    )
    if row is None:
        raise ResourceNotFound
    return row


async def _delete_messages(
    session: AsyncSession, scope: WorkspaceScope, conversation_id: UUID
) -> dict[str, int]:
    def mine(model: Any) -> tuple[Any, ...]:
        return (
            model.tenant_id == scope.tenant_id,
            model.environment_id == scope.environment_id,
        )

    out: dict[str, int] = {}
    message_ids = list(
        await session.scalars(
            select(PiMessage.id).where(
                *mine(PiMessage), PiMessage.conversation_id == conversation_id
            )
        )
    )
    run_ids = list(
        await session.scalars(
            select(PiAgentRun.id).where(
                *mine(PiAgentRun), PiAgentRun.conversation_id == conversation_id
            )
        )
    )
    if run_ids:
        out["tool_calls"] = _n(
            await session.execute(
                delete(PiToolCall).where(*mine(PiToolCall), PiToolCall.run_id.in_(run_ids))
            )
        )
    out["experiences"] = _n(
        await session.execute(
            delete(PiExperience).where(
                *mine(PiExperience), PiExperience.conversation_id == conversation_id
            )
        )
    )
    out["move_log"] = _n(
        await session.execute(
            delete(PiMoveLog).where(*mine(PiMoveLog), PiMoveLog.conversation_id == conversation_id)
        )
    )
    out["hypotheses"] = _n(
        await session.execute(
            delete(PiHypothesis).where(
                *mine(PiHypothesis), PiHypothesis.conversation_id == conversation_id
            )
        )
    )
    try:  # open items arrive with migration 0052
        async with session.begin_nested():
            out["open_items"] = _n(
                await session.execute(
                    delete(PiOpenItem).where(
                        *mine(PiOpenItem), PiOpenItem.conversation_id == conversation_id
                    )
                )
            )
    except ProgrammingError:
        pass
    if message_ids:
        out["learning_examples"] = _n(
            await session.execute(
                delete(PiLearningExample).where(
                    *mine(PiLearningExample), PiLearningExample.message_id.in_(message_ids)
                )
            )
        )
        out["reply_audits"] = _n(
            await session.execute(
                delete(PiReplyAudit).where(
                    *mine(PiReplyAudit), PiReplyAudit.message_id.in_(message_ids)
                )
            )
        )
        out["quarantine"] = _n(
            await session.execute(
                delete(PiQuarantine).where(
                    *mine(PiQuarantine), PiQuarantine.message_id.in_(message_ids)
                )
            )
        )
    if run_ids:  # runs point at messages, so they go before the messages
        out["agent_runs"] = _n(
            await session.execute(
                delete(PiAgentRun).where(*mine(PiAgentRun), PiAgentRun.id.in_(run_ids))
            )
        )
    out["messages"] = _n(
        await session.execute(
            delete(PiMessage).where(*mine(PiMessage), PiMessage.conversation_id == conversation_id)
        )
    )
    return out


async def clear_chat(
    session: AsyncSession, scope: WorkspaceScope, conversation_id: UUID
) -> dict[str, Any]:
    """Delete every message of the chat and reset it to a fresh start."""
    await _conversation(session, scope, conversation_id)
    removed = await _delete_messages(session, scope, conversation_id)
    await session.execute(
        update(PiConversation)
        .where(
            PiConversation.tenant_id == scope.tenant_id,
            PiConversation.environment_id == scope.environment_id,
            PiConversation.id == conversation_id,
        )
        .values(
            summary="",
            summary_message_count=0,
            last_message_preview="",
            unread_count=0,
            service_brief={},
            followup_due_at=None,
            clarification_count=0,
            failure_count=0,
            flow_state=None,
            flow_state_since=None,
        )
    )
    return {"action": "clear_chat", "removed": removed}


async def delete_chat(
    session: AsyncSession, scope: WorkspaceScope, conversation_id: UUID
) -> dict[str, Any]:
    """Clear the chat, then delete the conversation and what hangs on it."""
    await _conversation(session, scope, conversation_id)
    removed = await _delete_messages(session, scope, conversation_id)

    def mine(model: Any) -> tuple[Any, ...]:
        return (
            model.tenant_id == scope.tenant_id,
            model.environment_id == scope.environment_id,
        )

    for key, model in (
        ("pending_actions", PiPendingAction),
        ("handoffs", PiHandoff),
        ("staff_requests", PiStaffRequest),
        ("notes", PiConversationNote),
        ("tags", PiConversationTag),
    ):
        removed[key] = _n(
            await session.execute(
                delete(model).where(*mine(model), model.conversation_id == conversation_id)
            )
        )
    try:  # the offer log arrives with migration 0047
        async with session.begin_nested():
            removed["offer_log"] = _n(
                await session.execute(
                    delete(PiOfferLog).where(
                        *mine(PiOfferLog), PiOfferLog.conversation_id == conversation_id
                    )
                )
            )
    except ProgrammingError:
        pass
    kept: dict[str, int] = {}
    for key, record_model in (("documents", PiBrainDocument), ("payments", PiBrainPayment)):
        kept[key] = _n(
            await session.execute(
                update(record_model)
                .where(*mine(record_model), record_model.conversation_id == conversation_id)
                .values(conversation_id=None)
            )
        )
    removed["conversation"] = _n(
        await session.execute(
            delete(PiConversation).where(
                *mine(PiConversation), PiConversation.id == conversation_id
            )
        )
    )
    return {
        "action": "delete_chat",
        "removed": removed,
        "kept": kept,
        "kept_reasons": {
            "documents": "business records the company must be able to show",
            "payments": "financial records the company must be able to show",
            "customer_memory": "use Erase their data to remove what pi remembers about the person",
        },
    }
