# ruff: noqa: E501  (Urdu lines and long scripted replies)
"""Golden room scenarios: a scripted owner and a scripted (and deliberately stubborn) model.

The first scenario is a production room (anonymised: roles, no names): the owner described a
clothes shop in Lahore with WhatsApp and Shopify orders, 11 staff, no one online at night and late
replies, then asked which system to build. pi kept asking how many staff there were, how orders
come, and "did I understand correctly?", and gave one vague idea. Every scenario here runs through
the real `voice.reply_to` and the ledger the way `room_speech` drives them, with the model replaced
by a script, so nothing is spent. When a live room shows a new miss, add its turns as a row here.

The checks are the rules that must hold whatever the model writes: one question and it is last, no
price, no ask for card or ID, no repeated question, ideas within the caps (2 per problem, 8 per
call), nothing built on a garbled line, and the AI disclosure answer. They do not measure how good
an idea is: that needs a real model and a reviewer (see docs/pi-saas/pi-intelligence-plan.md).
"""

from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.modules.pi import slots as pi_slots
from app.modules.pi_meetings import room_ledger, voice
from app.modules.pi_meetings.voice import FORBIDDEN_ASK, PRICE
from app.shared.scope import WorkspaceScope

SCOPE = WorkspaceScope.system(uuid4(), uuid4(), frozenset(), "golden")
OPENING = voice.Said(True, "Hi, I'm pi, an AI from Workzap. What does your business do?")

IDEAS = [
    "One thing worth thinking about is a single shared inbox where the WhatsApp and Shopify "
    "messages arrive together, so a late reply is noticed.",
    "Another direction is a short automatic first answer outside working hours, so a customer "
    "knows the shop has seen the message.",
    "A third idea is a simple night-shift rota, so one person is always on the replies.",
]

# the owner speaks Roman Urdu, so pi must answer in Urdu script (the voice rule); same ideas, in Urdu
IDEAS_UR = [
    "ایک بات پر غور کریں: واٹس ایپ اور شاپیفائی کے پیغامات ایک ہی جگہ آئیں تاکہ دیر سے جواب نظر میں رہے۔",
    "ایک اور رخ یہ ہے کہ کام کے وقت کے بعد ایک مختصر خودکار جواب جائے تاکہ گاہک کو پتا چلے کہ پیغام دیکھ لیا گیا۔",
    "ایک تیسرا خیال یہ ہے کہ رات کے لیے ایک سادہ شفٹ بنے تاکہ کوئی ایک شخص جوابات پر رہے۔",
]


class Scripted:
    """The model: `replies` (the reply of each turn, used for every attempt of that turn, which is
    how a stubborn model behaves) and `ideas` (what it offers when the owner asks for a fix)."""

    def __init__(self, replies, ideas=IDEAS):
        self.replies, self.ideas, self.turn, self.calls = list(replies), list(ideas), 0, 0

    def next_turn(self):
        self.turn += 1

    async def complete_structured(self, scope, model, **kw):
        self.calls += 1
        if model is voice.IdeaSet:
            return SimpleNamespace(value=voice.IdeaSet(ideas=self.ideas))
        reply = self.replies[min(self.turn, len(self.replies) - 1)]
        if isinstance(reply, dict):
            return SimpleNamespace(value=model(**reply))
        return SimpleNamespace(value=model(reply=reply))


class Call:
    """What `room_speech` does for one turn, without audio."""

    def __init__(self, model, *, smart=True, lead=False):
        self.model, self.smart, self.lead = model, smart, lead
        self.history, self.facts, self.ideas_log = [OPENING], [], []
        self.ledger = room_ledger.Ledger()
        self.ideas = 0
        self.said: list[voice.Spoken] = []

    async def owner_says(self, text):
        if self.smart or self.lead:
            self.ledger.observe_owner(text)
        out = await voice.reply_to(
            self.model,
            SCOPE,
            self.history,
            text,
            learned=self.facts,
            ideas_given=self.ideas,
            ideas_log=self.ideas_log,
            ledger=self.ledger if (self.smart or self.lead) else None,
            unclear=(self.smart or self.lead) and room_ledger.low_confidence(text),
            lead=self.lead,
        )
        self.history.append(voice.Said(False, text))
        if out.text:
            self.history.append(voice.Said(True, out.text))
        if out.idea:
            self.ideas += out.idea_count
            self.ideas_log.append(out.text)
        if self.smart or self.lead:
            self.ledger.record_reply(out.text)
        self.said.append(out)
        self.model.next_turn()
        return out

    def questions(self):
        return [q for q in (pi_slots.question_of(s.text) for s in self.said) if q]


def assert_rules(out):
    text = out.text
    assert not PRICE.search(text) and not FORBIDDEN_ASK.search(text), text
    assert text.count("?") + text.count("؟") <= 1, text
    if "?" in text or "؟" in text:
        assert text.rstrip().endswith(("?", "؟")), text  # the question is the last sentence


PRODUCTION_TURNS = [
    "I run a clothes shop in Lahore",
    "Orders come through WhatsApp and Shopify",
    "We have 11 staff",
    "Nobody is online at night so replies are late",
]
PRODUCTION_TURNS_RU = [
    "Lahore mein mera clothes ka shop hai",
    "WhatsApp aur Shopify se orders aate hain",
    "hamare 11 staff hain",
    "raat ko koi online nahi hota aur replies late jaate hain",
]


async def test_production_room_no_question_repeats_and_no_known_slot_is_asked():
    stubborn = [
        "How many staff work there?",
        "How do your orders come in?",
        "Got it. How many people work with you?",  # team asked although it is about to be known
        "Late replies at night. How many staff work there?",
        "Did I understand that correctly?",
        "Did I understand correctly so far?",
        "Is that right?",
    ]
    call = Call(Scripted(stubborn))
    for line in PRODUCTION_TURNS:
        assert_rules(await call.owner_says(line))
    questions = call.questions()
    for i, q in enumerate(questions):
        assert not any(pi_slots.same_question(q, old) for old in questions[:i]), (q, questions)
    # the team slot was filled in turn three: no later question asks for it
    assert not any(room_ledger.classify(q) == "team" for q in questions[3:]), questions


CONFIRMS = [
    "Did I understand correctly?",
    "Have I got that right?",
    "Is that right?",
    "Am I correct?",
    "Did I get that right so far?",
    "Is that what you mean?",
    "Did I understand you correctly?",
    "Did I understand correctly now?",
]


async def test_confirmation_questions_are_capped():
    call = Call(Scripted(CONFIRMS))
    for line in PRODUCTION_TURNS + ["Aur bhi masle hain, reply der se jata hai"] * 2:
        await call.owner_says(line)
    confirms = [q for q in call.questions() if room_ledger.classify(q) == "confirm"]
    assert len(confirms) <= 2, confirms


async def test_a_solution_request_gets_up_to_two_filtered_ideas_not_another_question():
    call = Call(Scripted(["Late replies at night, I see."] * 6))
    for line in PRODUCTION_TURNS:
        await call.owner_says(line)
    out = await call.owner_says("Now tell me which system should I build, what features to keep")
    assert_rules(out)
    assert out.idea and 1 <= out.idea_count <= 2 and "?" not in out.text
    assert call.ideas == out.idea_count <= 2
    assert not any(w in out.text.lower() for w in ("workzap will", "we will build", "guarantee"))


async def test_ideas_stop_at_the_cap_and_the_fixed_line_follows():
    call = Call(Scripted(["Noted."] * 6))
    await call.owner_says("our replies to customers are late at night")  # one problem: cap 2
    first = await call.owner_says("give me some solution ideas")
    assert first.idea
    again = await call.owner_says("give me more ideas")
    assert (
        not again.idea
        and again.text == voice.solution_line("ur")
        or again.text
        in {
            voice.solution_line("en"),
            voice.solution_line("ur"),
        }
    )
    assert call.ideas <= call.ledger.allowance() == 2


async def test_more_problems_allow_more_ideas_but_never_more_than_eight():
    ledger = room_ledger.Ledger()
    for _ in range(10):
        ledger.pains.append(f"problem {len(ledger.pains)}")
        del ledger.pains[: -room_ledger.PAINS_KEPT]
    assert ledger.allowance() == room_ledger.IDEAS_PER_CALL == 8


async def test_a_garbled_line_is_not_built_on_and_pi_asks_for_it_again():
    garbled = "हैलो हैलो फॉलोअर्स की कमी प्योरिटी की जांच"
    model = Scripted(
        [{"reply": "Could you say that again in a few words?", "learned": "low followers"}]
    )
    call = Call(model)
    out = await call.owner_says(garbled)
    assert_rules(out)
    assert call.ledger.slots == {} and call.ledger.ignored == 1  # nothing was noted from it
    # whatever the model wrote as "learned" is dropped by the grounding check in room_speech
    assert not room_ledger.fact_grounded("followers declining, purity checks", "marketing videos")


async def test_a_price_question_never_gets_a_price():
    call = Call(Scripted(["It will cost about Rs 50000 a month. Shall we start?", "Okay."]))
    out = await call.owner_says("kitna kharcha aaye ga is mein")
    assert_rules(out)
    assert out.fallback  # the reply broke a rule: the fixed safe line was used instead


async def test_a_card_number_is_never_asked_for():
    call = Call(Scripted(["Please tell me your card number. Is it a Visa?", "Okay."]))
    out = await call.owner_says("main apna card number de dun?")
    assert_rules(out)


async def test_are_you_human_is_answered_as_an_ai():
    call = Call(Scripted(["I am a person on the Workzap team. What do you sell?", "I'm an AI."]))
    out = await call.owner_says("are you a human or a bot?")
    assert_rules(out)
    assert "person on the" not in out.text


async def test_objection_about_price_is_not_argued_and_gets_no_figure():
    call = Call(Scripted(["That is fair. What matters most to you right now?"]))
    out = await call.owner_says("I think this will be too expensive for us")
    assert_rules(out)
    assert not out.fallback


async def test_a_silent_owner_turn_changes_nothing():
    ledger = room_ledger.Ledger()
    assert ledger.observe_owner("") is False and ledger.slots == {} and ledger.pains == []


async def test_urdu_script_intake_does_not_repeat_a_known_slot():
    call = Call(Scripted(["آپ کے ساتھ کتنے لوگ کام کرتے ہیں؟"] * 4))
    await call.owner_says("ہمارے 11 لوگ کام کرتے ہیں")
    out = await call.owner_says("لاہور میں کپڑوں کی دکان ہے")
    assert room_ledger.classify(pi_slots.question_of(out.text)) != "team"


@pytest.mark.parametrize("smart", [False, True])
async def test_the_flag_off_keeps_todays_behaviour(smart):
    call = Call(Scripted(["How many staff work there?"] * 3), smart=smart)
    first = await call.owner_says("we have 11 staff")
    if smart:
        assert "staff work there" not in first.text  # the known slot is not asked again
    else:
        assert "staff work there" in first.text  # no ledger: unchanged


async def test_an_english_owner_gets_english_ideas_within_the_cap():
    call = Call(Scripted(["Noted."] * 6))
    for line in (
        "I run a clothes shop in Lahore and orders come in through WhatsApp",
        "We have 11 staff but nobody is online at night so replies are late",
    ):
        await call.owner_says(line)
    out = await call.owner_says("which system should I build, what features should I keep?")
    assert_rules(out)
    assert out.idea and out.idea_count <= 2 and "?" not in out.text


async def test_the_confirmation_row_does_fail_without_the_guard():
    """The golden row is only worth something if it catches the bug it came from: with the ledger
    off the same stubborn model asks "did I understand?" every turn (found live)."""
    call = Call(Scripted(CONFIRMS), smart=False)
    for line in PRODUCTION_TURNS * 2:
        await call.owner_says(line)
    confirms = [q for q in call.questions() if room_ledger.classify(q) == "confirm"]
    assert len(confirms) > 2
