"""The room call ledger: slots, repeat questions, grounding, solution requests."""

import pytest

from app.modules.pi_meetings import room_ledger as rl


def filled(*lines: str) -> rl.Ledger:
    ledger = rl.Ledger()
    for line in lines:
        ledger.observe_owner(line)
    return ledger


def test_slots_are_filled_from_the_owners_own_words():
    ledger = filled(
        "Lahore mein mera clothes ka shop hai",
        "WhatsApp aur Shopify se orders aate hain",
        "hamare 11 staff hain",
        "raat ko koi online nahi hota aur reply late jata hai",
    )
    for slot in ("business", "place", "channels", "team", "pain"):
        assert slot in ledger.slots, slot
    assert ledger.pending()[0] == "cost"  # "raat ko" says it happens every night


def test_urdu_script_fills_slots_too():
    ledger = filled("لاہور میں ہماری کپڑوں کی دکان ہے", "ہمارے 11 لوگ کام کرتے ہیں")
    assert {"place", "business", "team"} <= set(ledger.slots)


@pytest.mark.parametrize(
    ("question", "slot"),
    [
        ("How many staff work there?", "team"),
        ("Aapke paas kitne log kaam karte hain?", "team"),
        ("آپ کے ساتھ کتنے لوگ کام کرتے ہیں؟", "team"),
        ("How do your orders come in?", "channels"),
        ("Orders kaise aate hain?", "channels"),
        ("What does your business sell?", "business"),
        ("Which city are you in?", "place"),
        ("How often does that happen?", "frequency"),
        ("Did I understand that correctly?", "confirm"),
        ("Kya maine theek samjha?", "confirm"),
        ("ٹھیک سمجھا نا میں نے؟", "confirm"),
    ],
)
def test_a_question_is_mapped_to_the_slot_it_asks_about(question, slot):
    assert rl.classify(question) == slot


def test_a_question_about_a_known_slot_is_blocked():
    ledger = filled("hamare 11 staff hain")
    assert ledger.blocks("I see. How many staff work there?") == "slot_known:team"
    assert ledger.blocks("Which city are you in?") == ""


def test_the_same_question_again_is_blocked_even_paraphrased():
    ledger = rl.Ledger()
    ledger.record_reply("How do your orders come in?")
    assert ledger.blocks("How do your orders come in?") == "repeat_question"
    assert ledger.blocks("How are the orders received by you?").startswith("asked_before")
    assert ledger.blocks("Which city are you in?") == ""


def test_a_slot_asked_once_without_an_answer_is_not_asked_again_in_other_words():
    ledger = rl.Ledger()
    ledger.record_reply("How many staff work there?")
    assert ledger.blocks("How many people work with you?") == "asked_before:team"
    assert ledger.blocks("آپ کے ساتھ کتنے لوگ کام کرتے ہیں؟") == "asked_before:team"


def test_did_i_understand_is_capped_to_one_every_few_turns():
    ledger = rl.Ledger()
    assert ledger.blocks("Did I understand that correctly?") == ""
    ledger.record_reply("Did I understand that correctly?")
    for _ in range(rl.CONFIRM_GAP - 1):
        ledger.record_reply("Right.")
        assert ledger.blocks("Is that right?") == "confirm_cap"
    ledger.record_reply("Okay.")
    assert ledger.blocks("Is that right?") == ""


def test_a_garbled_line_fills_nothing_and_is_flagged():
    junk = "हैलो हैलो फॉलोअर्स की कमी"  # Devanagari: a wrong guess of the language
    assert rl.low_confidence(junk)
    assert rl.low_confidence("hello hello hello hello hello hello")
    assert rl.low_confidence("")
    assert not rl.low_confidence("hamari dukaan Lahore mein hai")
    ledger = rl.Ledger()
    assert ledger.observe_owner(junk) is False and ledger.slots == {} and ledger.ignored == 1


def test_a_fact_must_be_traceable_to_what_the_owner_said():
    said = "we run a clothes shop in Lahore with 11 staff and late replies at night"
    assert rl.fact_grounded("clothes shop, team of 11", said)
    assert not rl.fact_grounded("team of 40", said)  # a figure nobody said
    assert not rl.fact_grounded("followers declining, purity checks", said)  # invented problems
    assert rl.fact_grounded("", said)
    # words in another language cannot be compared: only the figures are checked
    assert rl.fact_grounded("late replies at night", "raat ko reply late jata hai")


@pytest.mark.parametrize(
    "text",
    [
        "kaun sa system banaun, features batao",
        "which system should I build?",
        "what features should I keep",
        "aap kya kar sakte hain",
        "give me solution ideas",
        "mujhe solution chahiye",
        "کون سا سسٹم بناؤں",
    ],
)
def test_the_owner_asking_what_to_build_is_a_solution_request(text):
    assert rl.asks_solution(text)


@pytest.mark.parametrize(
    "text",
    ["hamare 11 staff hain", "kitna kharcha aaye ga", "we fix phones", "reply late jata hai"],
)
def test_describing_a_problem_or_asking_a_price_is_not_a_solution_request(text):
    assert not rl.asks_solution(text)


def test_ideas_are_allowed_two_per_problem_and_eight_per_call():
    ledger = rl.Ledger()
    assert ledger.allowance() == 2  # before any problem is known: one problem's worth
    for pain in (
        "reply late",
        "no one online at night",
        "orders missed",
        "stock mismatch",
        "x y z",
    ):
        ledger.pains.append(pain)
    assert ledger.allowance() == 8
    ledger.pains.extend(["a", "b", "c"])
    assert ledger.allowance() == 8  # never more than 8 in one call


def test_strip_question_keeps_the_statement():
    assert rl.strip_question("Late replies at night, that hurts. How many staff work there?") == (
        "Late replies at night, that hurts."
    )
    assert rl.strip_question("Understood.") == "Understood."


def test_next_question_asks_what_is_unknown_once_then_stops():
    ledger = filled("Lahore mein clothes ka shop hai")
    first = ledger.next_question("en")
    assert first and "?" in first
    ledger.record_reply(first)
    second = ledger.next_question("en")
    assert second and second != first
    for slot in list(ledger.pending()):
        ledger.asked_slots.append(slot)
    assert ledger.next_question("en") == rl.NEXT_QUESTION["anything_else"][0]
    ledger.asked_slots.append("anything_else")
    assert ledger.next_question("en") == ""
