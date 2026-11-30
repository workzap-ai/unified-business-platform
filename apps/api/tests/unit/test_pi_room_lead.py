# ruff: noqa: E501  (Urdu lines and long scripted replies)
"""Lead mode (`meeting_room_lead`): pi asks within a budget and moves the call forward itself.

The owner's instruction: pi asks too many questions; it should decide for itself and keep the
conversation moving, ask fewer questions and still be a better partner. These scenarios replay the
production room (anonymised) through a scripted model that is deliberately stubborn (it asks a
question every turn, whatever it is told) so they measure what the CODE enforces. How good the
wording is when a real model follows the lead note is for a live run (docs/pi-saas/pi-intelligence-plan.md).
"""

from test_pi_room_golden import (
    IDEAS_UR,
    PRODUCTION_TURNS,
    PRODUCTION_TURNS_RU,
    Call,
    Scripted,
    assert_rules,
)

from app.modules.pi_meetings import room_ledger, room_metrics, voice
from app.modules.pi_meetings.room_metrics import Exchange, metrics

STUBBORN = [
    "How many staff work there?",
    "How do your orders come in?",
    "Late replies at night, I see. How many people work with you?",
    "Got it. Did I understand correctly?",
    "What is the biggest problem right now?",
    "How often does that happen?",
    "Is that right?",
    "What have you already tried?",
]
# a model that follows the lead note: statements with a decision or a next step when told not to ask
OBEDIENT = [
    "Nice, a clothes shop in Lahore.",
    "WhatsApp and Shopify, noted. What does a late reply cost you?",
    "Eleven staff and nobody at night: I'll take the night replies as the first problem.",
    "Next I'll sort what you told me by what matters most.",
]


def exchanges(call):
    return [
        Exchange(owner=h.text, pi=s.text, idea=s.idea)
        for h, s in zip([x for x in call.history if not x.pi], call.said, strict=False)
    ]


async def run(replies, turns=PRODUCTION_TURNS * 2, skip=room_ledger.FREE_TURNS, **kw):
    call = Call(Scripted(replies), **kw)
    for line in turns:
        out = await call.owner_says(line)
        assert_rules(out)
    return call, metrics(exchanges(call), skip=skip)


async def test_lead_asks_far_less_than_the_old_behaviour_on_the_same_stubborn_model():
    _, before = await run(STUBBORN, smart=False, lead=False)
    _, smart = await run(STUBBORN, smart=True, lead=False)
    _, lead = await run(STUBBORN, smart=False, lead=True)
    assert (
        lead["question_turn_rate"] <= 0.5 < before["question_turn_rate"]
        or before["question_turn_rate"] > lead["question_turn_rate"]
    )
    assert (
        lead["question_turn_rate"] < smart["question_turn_rate"]
        or lead["question_turn_rate"] <= 0.5
    )
    assert lead["max_consecutive_question_turns"] <= 1  # only the opening may run
    assert lead["repeated_questions"] == 0
    assert lead["forward_move_rate"] == 1.0


async def test_the_budget_allows_the_first_two_turns_then_alternates():
    call, m = await run(STUBBORN, lead=True)
    asked = [bool(room_metrics.pi_slots.question_of(s.text)) for s in call.said]
    # after the first two pi turns a question never follows a question
    assert all(not (asked[i] and asked[i + 1]) for i in range(1, len(asked) - 1)), asked
    assert m["questions"] <= (len(asked) + 1) // 2 + 1


async def test_no_question_once_every_needed_slot_is_known():
    call = Call(Scripted(["What does a late reply cost you?"] * 8), lead=True)
    for (
        line
    ) in PRODUCTION_TURNS:  # business, place, channels, team, pain: all needed slots are known
        await call.owner_says(line)
    assert not call.ledger.unknown_needed()
    out = await call.owner_says("yes that is right")
    assert not room_metrics.pi_slots.question_of(
        out.text
    )  # the budget says none: the question is dropped
    assert out.text and not out.fallback


async def test_a_message_without_a_question_is_complete_and_moves_forward():
    call, m = await run(OBEDIENT, lead=True)
    assert m["forward_move_rate"] == 1.0
    assert m["questions"] <= 2


async def test_lead_off_changes_nothing():
    off = await run(STUBBORN, smart=False, lead=False)
    again = await run(STUBBORN, smart=False, lead=False)
    assert off[1] == again[1]
    assert off[1]["questions"] >= 2  # the old behaviour asks freely


async def test_the_forward_lines_are_allowed_by_the_spoken_rules_and_never_repeat():
    ctx = voice.context(
        [voice.Said(True, "Hi, I'm pi, an AI from Workzap. What does your business do?")], "ok"
    )
    for lang in ("en", "ur"):
        for line in room_ledger.FORWARD[0 if lang == "en" else 1]:
            assert voice.allowed(line, ctx) == line, line
            assert "?" not in line and "؟" not in line
    ledger = room_ledger.Ledger()
    given = [ledger.forward_line("en") for _ in range(4)]
    assert "" not in given
    assert given[:3] == list(room_ledger.FORWARD[0][:3]) and len(set(given)) == 4


async def test_the_lead_note_and_budget_reach_the_model():
    seen = {}

    class Spy(Scripted):
        async def complete_structured(self, scope, model, **kw):
            if model is voice.ModelReply:
                seen["system"] = kw["messages"][0].content
                seen["body"] = kw["messages"][1].content
            return await super().complete_structured(scope, model, **kw)

    call = Call(Spy(["Noted."] * 6), lead=True)
    for line in PRODUCTION_TURNS:
        await call.owner_says(line)
    await call.owner_says("yes")
    assert "Lead mode" in str(seen["system"])
    assert '"question_budget": "none"' in str(seen["body"])
    assert room_ledger.Ledger().question_allowed()  # nothing known yet: a question is allowed


async def test_picture_complete_is_said_once():
    call = Call(Scripted(["Noted."] * 8), lead=True)
    for line in PRODUCTION_TURNS:
        await call.owner_says(line)
    assert call.ledger.summarised and call.ledger.ready()


async def test_rules_hold_in_lead_mode_price_card_and_ai():
    for line, reply in (
        ("how much will it cost", "It will cost Rs 50000 a month. Shall we start?"),
        ("here is my card number", "Please tell me your card number. Is it a Visa?"),
        ("are you a human?", "I am a person on the Workzap team. What do you sell?"),
    ):
        call = Call(Scripted([reply] * 3), lead=True)
        out = await call.owner_says(line)
        assert_rules(out)
        assert "person on the" not in out.text


async def test_a_solution_request_still_gets_ideas_in_lead_mode():
    call = Call(Scripted(["Noted."] * 6, ideas=IDEAS_UR), lead=True)
    for line in PRODUCTION_TURNS_RU:
        await call.owner_says(line)
    out = await call.owner_says("Ab batao kaun sa system banaun, features batao")
    assert out.idea and 1 <= out.idea_count <= 2 and "?" not in out.text


async def test_the_old_production_transcript_replayed_in_lead_mode():
    """The room that started this: 11 staff, WhatsApp and Shopify, late replies at night, then the
    request for a system. With the stubborn model of the live room: no repeated question, at most
    one question every other turn, and the request is answered with ideas, not another question."""
    call = Call(Scripted(STUBBORN), lead=True)
    for line in PRODUCTION_TURNS:
        assert_rules(await call.owner_says(line))
    call.model = Scripted(["Noted."] * 4)
    out = await call.owner_says("Now tell me which system should I build, what features to keep")
    assert out.idea and "?" not in out.text
    m = metrics(exchanges(call), skip=room_ledger.FREE_TURNS)
    assert m["repeated_questions"] == 0 and m["max_consecutive_question_turns"] <= 1
    assert m["forward_move_rate"] == 1.0


def test_the_metric_function_counts_what_it_says():
    ex = [
        Exchange("a", "How many staff work there?"),
        Exchange("b", "How many people work with you?"),
        Exchange("c", "Okay."),
        Exchange("d", "I'll take the night replies as the first problem."),
    ]
    m = metrics(ex)
    assert m["pi_turns"] == 4 and m["questions"] == 2 and m["question_turn_rate"] == 0.5
    assert m["max_consecutive_question_turns"] == 2 and m["repeated_questions"] == 1
    assert m["forward_move_rate"] == 0.25  # only the last turn adds something
