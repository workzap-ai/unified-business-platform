"""Offline measures of how a call went, from its lines alone (no model, no audio).

Used by the golden scenarios and by any scripted or recorded call to compare behaviours: how often
pi asks, whether it asks on consecutive turns, whether every turn moves the conversation forward,
and whether it asks the same thing twice. A real-model run can feed the same function.

Forward move: a turn that adds something, either a free idea, or a statement of at least three
words once its question (if any) is taken away. A bare "Okay." or a lone question is not forward.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from app.modules.pi import slots as pi_slots
from app.modules.pi_meetings import room_ledger

FORWARD_MIN_WORDS = 3


@dataclass(frozen=True)
class Exchange:
    owner: str
    pi: str
    idea: bool = False


def _statement(text: str) -> str:
    return room_ledger.strip_question(text) if pi_slots.question_of(text) else text


def forward(exchange: Exchange) -> bool:
    if exchange.idea:
        return True
    return len(_statement(exchange.pi).split()) >= FORWARD_MIN_WORDS


def metrics(exchanges: Sequence[Exchange], skip: int = 0) -> dict[str, float]:
    """Question rate, consecutive-question run, forward-move rate and repeats for one call.
    `skip` leaves out the first pi turns (the opening, where lead mode lets every turn ask)."""
    exchanges = list(exchanges)[skip:]
    turns = [e for e in exchanges if e.pi.strip()]
    asked = [pi_slots.question_of(e.pi) for e in turns]
    question_turns = [bool(q) for q in asked]
    run = best = 0
    for flag in question_turns:
        run = run + 1 if flag else 0
        best = max(best, run)
    repeats = 0
    kinds: list[str] = []
    seen: list[str] = []
    for q in (q for q in asked if q):
        kind = room_ledger.classify(q)
        if any(pi_slots.same_question(q, old) for old in seen) or (kind and kind in kinds):
            repeats += 1
        seen.append(q)
        if kind:
            kinds.append(kind)
    count = len(turns) or 1
    return {
        "pi_turns": float(len(turns)),
        "silent_turns": float(len(exchanges) - len(turns)),
        "questions": float(sum(question_turns)),
        "question_turn_rate": sum(question_turns) / count,
        "max_consecutive_question_turns": float(best),
        "forward_move_rate": sum(forward(e) for e in turns) / count,
        "repeated_questions": float(repeats),
    }
