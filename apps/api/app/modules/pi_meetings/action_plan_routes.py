"""The proposed plan after a meeting (`GET /api/v1/pi/meeting-intel/{id}/action-plan`).

Read only. It shows what a person could approve next (tasks, timed follow-ups, notes) and a draft
recap for staff to send. Nothing runs and nothing is sent here. Needs the PI product,
`pi.meetings.read`, the meeting-intelligence flag and `brain.meeting_actions` (off by default).
"""

from dataclasses import asdict
from typing import Any
from uuid import UUID

from fastapi import APIRouter
from sqlalchemy import select

from app.modules.access.dependencies import Scope, Session
from app.modules.audit.service import record
from app.modules.pi.configuration import settings_row
from app.modules.pi_meetings import action_plan
from app.modules.pi_meetings.models import PiMeetingInsight
from app.modules.pi_meetings.routes import _gate, _meeting
from app.shared.errors import BusinessRuleViolation

router = APIRouter(prefix="/pi/meeting-intel", tags=["pi-meeting-intel"])


@router.get("/{meeting_id}/action-plan")
async def get_action_plan(meeting_id: UUID, scope: Scope, session: Session) -> dict[str, Any]:
    await _gate(session, scope, "pi.meetings.read")
    brain = (await settings_row(session, scope)).response_rules.get("brain") or {}
    if brain.get("meeting_actions") is not True:
        raise BusinessRuleViolation(
            "MEETING_ACTIONS_OFF", "Meeting action plans are not switched on here", 403
        )
    meeting = await _meeting(session, scope, meeting_id)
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
    plan = action_plan.build(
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
