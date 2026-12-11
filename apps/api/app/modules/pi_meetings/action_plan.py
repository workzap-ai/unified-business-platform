"""What should happen after a meeting: a proposed plan, never an action.

Built from the insights a reviewer approved or edited. Only a `stated` item is ever mapped to a
tool; an inferred, estimated or recommended item is listed as a suggestion and never acts. Each
line keeps the transcript lines it came from, so a person can check it.

Mapping (no model call):
* action, commitment        -> `create_staff_task`
* next_step with a due time -> `schedule_followup` when the time is a plain relative one
                               (tomorrow, kal, next week, in N days), else `create_staff_task`
* decision                  -> `write_note`
* question                  -> a staff request (a person decides; not an allow-list tool)

Every proposed call is checked by `execution_tools.validate`, the same check a live run uses.
Nothing here runs a tool or sends a message: the caller shows the plan, and a person approves.

The recap is a short draft for staff to send. It carries only stated, approved lines, roles never
names, no price and no personal data, in plain British English with no question and no
exclamation mark. pi never sends it.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from app.modules.pi import execution_tools
from app.modules.pi.memory_ledger import redacted
from app.modules.pi_meetings.insight_rules import PRICE

REVIEWED = frozenset({"approved", "edited"})
TITLE_WORDS = 8
RECAP_LINES = 6
TEXT_CAP = 600
RECAP_LINE_CAP = 300  # a longer line is left out of the recap, never cut mid-sentence
ROLES = {"customer": "Customer", "staff": "Staff"}
_EMOJI = re.compile("[\U0001f300-\U0001faff☀-➿]")
_DAYS = re.compile(r"\bin\s+(\d{1,2})\s+days?\b", re.IGNORECASE)
_RELATIVE = (
    (("tomorrow", "kal"), 1),
    (("next week", "agle hafte", "agley hafte"), 7),
)


@dataclass(frozen=True)
class Item:
    kind: str
    basis: str
    text: str  # the reviewer's edited wording when there is one
    review_status: str
    owner_label: str = ""
    due_text: str = ""
    segment_refs: tuple[int, ...] = ()


@dataclass
class Line:
    kind: str
    text: str
    refs: tuple[int, ...]
    tool: str = ""  # "" when no tool is proposed
    params: dict[str, Any] = field(default_factory=dict)
    owner: str = ""
    due: str = ""
    note: str = ""  # why nothing is proposed, or what a person must decide


@dataclass
class Plan:
    lines: list[Line] = field(default_factory=list)
    suggestions: list[Line] = field(default_factory=list)  # inferred items: never mapped to a tool


def due_in_days(due_text: str) -> int | None:
    """Whole days for a plain relative time, else None (a weekday or a date is not guessed)."""
    text = " ".join(str(due_text or "").lower().split())
    found = _DAYS.search(text)
    if found:
        days = int(found.group(1))
        return days if 1 <= days <= 30 else None
    for words, days in _RELATIVE:
        if any(w in text for w in words):
            return days
    return None


def _unsafe(text: str) -> bool:
    """A price, a question or a stray emoji: never written into a recap or a due time."""
    return bool(
        PRICE.search(text) or _EMOJI.search(text) or any(c in text for c in "?!\u061f\u00a1")
    )


def _due(raw: str) -> str:
    """A due time that carries nothing but time: redacted, and dropped when it is not plain."""
    text = " ".join(redacted(raw, 40).split())
    return "" if _unsafe(text) else text


def _title(text: str) -> str:
    return " ".join(text.split()[:TITLE_WORDS])


def _line(item: Item) -> Line:
    params: dict[str, Any]
    text = " ".join(redacted(item.text, TEXT_CAP).split())
    owner = ROLES.get(item.owner_label.strip().lower(), "")  # a name is never an owner
    due = _due(item.due_text)
    base = Line(item.kind, text, item.segment_refs, owner=owner, due=due)
    if PRICE.search(text) and item.kind != "question":
        base.note = "it carries a price: a person writes that, so no step is proposed"
        return base
    if item.kind in {"action", "commitment"}:
        tool, params = "create_staff_task", {"title": _title(text), "detail": text}
        if owner:
            params["assignee_role"] = owner.lower()
    elif item.kind == "next_step":
        days = due_in_days(due)
        if days is not None:
            tool, params = "schedule_followup", {"note": text, "due_in_days": days}
        else:
            tool, params = "create_staff_task", {"title": _title(text), "detail": text}
            base.note = "no plain due time was stated, so it is a task, not a timed follow-up"
    elif item.kind == "decision":
        tool, params = "write_note", {"text": text}
    elif item.kind == "question":
        base.note = "a person answers this: it becomes a staff request, not a tool call"
        return base
    else:
        base.note = "reviewed information only"
        return base
    why = execution_tools.validate(tool, params)
    if why:
        base.note = f"not proposed: {why}"
        return base
    base.tool, base.params = tool, params
    return base


def build(items: Sequence[Item]) -> Plan:
    plan = Plan()
    for item in items:
        if item.review_status not in REVIEWED or not item.text.strip():
            continue
        if item.basis != "stated":
            plan.suggestions.append(
                Line(
                    item.kind,
                    " ".join(redacted(item.text, TEXT_CAP).split()),
                    item.segment_refs,
                    note="a suggestion: never acts",
                )
            )
            continue
        plan.lines.append(_line(item))
    return plan


def recap(plan: Plan) -> str:
    """A short draft for staff to send, or "" when nothing stated and safe was agreed."""
    decided: list[str] = []
    next_steps: list[str] = []
    for line in plan.lines:
        text = line.text
        if not text or len(text) > RECAP_LINE_CAP or _unsafe(text):
            continue  # a price, a question, a stray emoji or a line too long to keep whole
        if line.kind == "decision":
            decided.append(text)
        elif line.kind in {"action", "commitment", "next_step"}:
            who = {"Customer": "You", "Staff": "We"}.get(line.owner.capitalize(), "")
            when = f" ({line.due})" if line.due and not _unsafe(line.due) else ""
            next_steps.append(f"{who + ': ' if who else ''}{text}{when}")
    if not decided and not next_steps:
        return ""
    out = ["Thank you for your time today. A short note of what we agreed."]
    if decided:
        out += ["", "Agreed:", *[f"- {t}" for t in decided[:RECAP_LINES]]]
    if next_steps:
        out += ["", "Next steps:", *[f"- {t}" for t in next_steps[:RECAP_LINES]]]
    out += ["", "Please tell us if anything here is not right."]
    return "\n".join(out)
