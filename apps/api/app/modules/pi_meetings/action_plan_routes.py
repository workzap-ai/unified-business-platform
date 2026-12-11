"""The proposed plan after a meeting (`GET /api/v1/pi/meeting-intel/{id}/action-plan`).

Read only. It shows what a person could approve next (tasks, timed follow-ups, notes) and a draft
recap for staff to send. Nothing runs and nothing is sent here. Needs the PI product,
`pi.meetings.read`, the meeting-intelligence flag and `brain.meeting_actions` (off by default).
"""

from dataclasses import asdict
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.modules.access.dependencies import Scope, Session
from app.modules.audit.service import record
from app.modules.pi.configuration import settings_row
from app.modules.pi.memory_ledger import redacted
from app.modules.pi.models import PiConversation, PiMessage
from app.modules.pi.service import PiService
from app.modules.pi_meetings import action_plan
from app.modules.pi_meetings.brain_bridge import _conversation
from app.modules.pi_meetings.models import PiMeeting, PiMeetingInsight
from app.modules.pi_meetings.routes import _gate, _meeting
from app.shared.errors import BusinessRuleViolation

router = APIRouter(prefix="/pi/meeting-intel", tags=["pi-meeting-intel"])

MAX_CHARS = 900


class RecapInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # the person's own wording; empty means the draft as it stands
    text: str = Field(default="", max_length=2000)


async def _switched_on(session: Any, scope: Any) -> None:
    brain = (await settings_row(session, scope)).response_rules.get("brain") or {}
    if brain.get("meeting_actions") is not True:
        raise BusinessRuleViolation(
            "MEETING_ACTIONS_OFF", "Meeting action plans are not switched on here", 403
        )


async def _plan(session: Any, scope: Any, meeting: PiMeeting) -> action_plan.Plan:
    rows = (
        await session.scalars(
            select(PiMeetingInsight)
            .where(
                PiMeetingInsight.tenant_id == scope.tenant_id,
                PiMeetingInsight.environment_id == scope.environment_id,
                PiMeetingInsight.meeting_id == meeting.id,
                PiMeetingInsight.review_status.in_(sorted(action_plan.REVIEWED)),
            )
            .order_by(PiMeetingInsight.created_at, PiMeetingInsight.id)
        )
    ).all()
    return action_plan.build(
        [
            action_plan.Item(
                kind=r.kind,
                basis=r.basis,
                text=r.edited_text or r.text,
                review_status=r.review_status,
                owner_label=r.owner_label,
                due_text=r.due_text,
                segment_refs=tuple(r.segment_refs or []),
            )
            for r in rows
        ]
    )


@router.get("/{meeting_id}/action-plan")
async def get_action_plan(meeting_id: UUID, scope: Scope, session: Session) -> dict[str, Any]:
    await _gate(session, scope, "pi.meetings.read")
    await _switched_on(session, scope)
    meeting = await _meeting(session, scope, meeting_id)
    plan = await _plan(session, scope, meeting)
    await record(
        session,
        "pi.meeting_action_plan_viewed",
        scope=scope,
        entity_type="pi_meeting",
        entity_id=meeting.id,
        details={"lines": len(plan.lines), "suggestions": len(plan.suggestions)},
    )
    await session.commit()
    return {
        "lines": [asdict(line) for line in plan.lines],
        "suggestions": [asdict(line) for line in plan.suggestions],
        "recap_draft": action_plan.recap(plan),
        "note": "A proposal only: nothing has run and nothing has been sent.",
    }


def _key(meeting_id: UUID) -> str:
    return f"meeting-recap:{meeting_id.hex}"


@router.post("/{meeting_id}/send-recap", status_code=201)
async def send_recap(
    meeting_id: UUID, data: RecapInput, request: Request, scope: Scope, session: Session
) -> dict[str, Any]:
    """Queue the recap to the customer's conversation, once, after a person pressed send.

    pi never sends this by itself. The message goes through `PiService.human_message`, the same path
    as any person's reply in the inbox, so a person must have taken the chat over, the customer
    must have written in the last 24 hours, and the reply permission is needed. The words are
    redacted again and refused if they carry a price, a question, an exclamation or an emoji."""
    await _gate(session, scope, "pi.meetings.approve")
    await _switched_on(session, scope)
    meeting = await _meeting(session, scope, meeting_id)
    if meeting.customer_id is None:
        raise BusinessRuleViolation(
            "MEETING_NOT_LINKED", "Link this meeting to a customer first", 422
        )
    conversation_id = await _conversation(session, scope, meeting.customer_id)
    if conversation_id is None:
        raise BusinessRuleViolation(
            "MEETING_NO_CONVERSATION", "This customer has no conversation to send to", 422
        )
    done = await session.scalar(
        select(PiMessage).where(
            PiMessage.tenant_id == scope.tenant_id,
            PiMessage.environment_id == scope.environment_id,
            PiMessage.idempotency_key == _key(meeting.id),
        )
    )
    if done is not None:
        return {"message_id": str(done.id), "status": done.status, "again": True}
    draft = action_plan.recap(await _plan(session, scope, meeting))
    words = redacted(data.text.strip() or draft, MAX_CHARS)
    if not words:
        raise BusinessRuleViolation("MEETING_EDIT_REFUSED", "There is nothing to send", 422)
    if action_plan.unsafe(words):
        raise BusinessRuleViolation(
            "MEETING_RECAP_REFUSED",
            "A recap cannot carry a price, a question, an exclamation mark or an emoji",
            422,
        )
    message = await PiService(session, scope).human_message(conversation_id, words)
    message.idempotency_key = _key(meeting.id)
    conversation = await session.get(PiConversation, conversation_id)
    if conversation is not None:
        conversation.last_message_preview = words[:200]
    await record(
        session,
        "pi.meeting_recap_sent",
        scope=scope,
        entity_type="pi_meeting",
        entity_id=meeting.id,
        details={"message_id": str(message.id), "chars": len(words)},
    )
    await session.commit()
    await request.app.state.queue.enqueue(
        "send_pi_message", str(message.id), job_id=f"send:{message.id}"
    )
    return {"message_id": str(message.id), "status": message.status, "again": False}
