"""Small talk (spec 2.0.1 "Small talk, briefly"): a greeting, a "how are you", thanks, a goodbye, a
tired or happy remark, "let's talk". One short line in the person's language, then back to them.
Detection is conservative: anything with business content goes to the model as before."""

import re

import pytest

from app.modules.pi import constitution, smalltalk
from app.modules.pi.smalltalk import Kind


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("How are you?", Kind.HOW_ARE_YOU),
        ("hi, how are you doing today", Kind.HOW_ARE_YOU),
        ("Good morning, how are you?", Kind.HOW_ARE_YOU),
        ("what's up", Kind.HOW_ARE_YOU),
        ("kaise ho bhai", Kind.HOW_ARE_YOU),
        ("kya hal hai", Kind.HOW_ARE_YOU),
        ("hope you are well", Kind.HOW_ARE_YOU),
        ("bohat shukriya", Kind.THANKS),
        ("thanks a ton", Kind.THANKS),
        ("thank u", Kind.THANKS),
        ("How was your day?", Kind.HOW_ARE_YOU),
        ("Aap kese ho?", Kind.HOW_ARE_YOU),
        ("aap kaise hain pi", Kind.HOW_ARE_YOU),
        ("Kya haal hai?", Kind.HOW_ARE_YOU),
        ("salam bhai kya haal hai", Kind.HOW_ARE_YOU),
        ("Aaj kya chal raha hai?", Kind.HOW_ARE_YOU),
        ("Thank you", Kind.THANKS),
        ("Thank you PI.", Kind.THANKS),
        ("thanks so much!", Kind.THANKS),
        ("shukriya bhai", Kind.THANKS),
        ("Jazak Allah khair", Kind.THANKS),
        ("bye", Kind.GOODBYE),
        ("Good night", Kind.GOODBYE),
        ("Allah hafiz", Kind.GOODBYE),
        ("I am tired", Kind.STRAIN),
        ("i'm so stressed today", Kind.STRAIN),
        ("Yaar bohat pareshan hoon", Kind.STRAIN),
        ("main thak gaya hoon", Kind.STRAIN),
        ("I am happy today", Kind.GOOD_NEWS),
        ("good news", Kind.GOOD_NEWS),
        ("Aaj mera kaam acha ho gaya", Kind.GOOD_NEWS),
        ("my day went well", Kind.GOOD_NEWS),
        ("Let's talk", Kind.LETS_TALK),
        ("Mujhe aapse ek baat karni hai", Kind.LETS_TALK),
        ("ek baat karni thi", Kind.LETS_TALK),
        ("mujhe ek sawal poochna hai", Kind.LETS_TALK),
    ],
)
def test_a_social_message_is_recognised(text: str, kind: Kind) -> None:
    assert smalltalk.classify(text) == kind


@pytest.mark.parametrize(
    "text",
    [
        "hi",  # a bare greeting has its own fixed path
        "no problem",
        "sup",
        "what are you doing?",  # a question about pi, not a pleasantry
        "kya chal raha hai",  # a status chase on a job
        "can we talk?",  # often means "get me a person"
        "baat karni hai",
        "hello",
        "Good morning",
        "How are you managing the stock?",
        "thanks, but the stock still runs out every week",
        "thank you, can you send the quote?",
        "pareshan hoon stock khatam ho jata hai",
        "I am tired of chasing payments from customers",
        "aap kese ho aur price kya hai",
        "kya haal hai, mera order nahi aya",
        "Aaj mera kaam acha ho gaya, 4 shops ka stock mil gaya",
        "I want to talk about my shop in Lahore",
        "I have a question about the invoice",
        "Mujhe Shopify app ka idea aya hai",
        "WorkZap ka kaam kaisa chal raha hai?",
        "are you human?",
        "who are you",
        "",
        "ok",
        "I can't take it anymore",  # distress is never small talk
        "mayoos ho gaya hoon",
    ],
)
def test_anything_with_business_content_or_distress_is_left_to_the_model(text: str) -> None:
    assert smalltalk.classify(text) is None


def test_the_setting_is_off_unless_exactly_true() -> None:
    assert smalltalk.enabled({"brain": {"small_talk": True}})
    assert not smalltalk.enabled({"brain": {"small_talk": "true"}})
    assert not smalltalk.enabled({"brain": {}})
    assert not smalltalk.enabled(None)


HISTORY = [{"role": "customer", "text": "salam"}, {"role": "ai", "text": "Hi."}]


def context(roman: bool, noted: bool = False, history: list | None = None) -> dict:
    return {
        "history": HISTORY if history is None else history,
        "reply_language": "roman_ur" if roman else "en",
        "noted_problems": [{"ref": "p1", "title": "Stock runs out"}] if noted else [],
        "pi_mode": "brain",
    }


def every_reply():
    for kind in Kind:
        for roman in (False, True):
            for state in ("new", "mid", "returning"):
                for step in range(6):  # as many different histories as there are variants
                    recent = [
                        f"Earlier reply number {i} about something else." for i in range(step)
                    ]
                    yield kind, roman, state, recent


@pytest.mark.parametrize(("kind", "roman", "state", "recent"), list(every_reply()))
def test_every_reply_obeys_the_voice_rules(kind, roman, state, recent) -> None:
    text = smalltalk.reply(kind, roman=roman, state=state, recent=recent)
    words = text.split()
    assert 1 <= len(words) <= 30, text  # short: one line, then back to them
    assert "!" not in text
    assert not re.search(r"[\U0001F300-\U0001FAFF☀-➿]", text)  # no emoji by default
    questions = [s for s in re.split(r"(?<=[.?])\s+", text) if s.endswith("?")]
    assert len(questions) <= 1
    if questions:
        assert text.rstrip().endswith("?")  # the question is the last sentence (R-VOICE-02)
    assert not re.search(r"\b(?:amazing|awesome|great question|absolutely|happy to)\b", text, re.I)


@pytest.mark.parametrize(("kind", "roman", "state", "recent"), list(every_reply()))
def test_every_reply_passes_the_constitution_linter_after_the_first_message(
    kind, roman, state, recent
) -> None:
    text = smalltalk.reply(kind, roman=roman, state=state, recent=recent)
    ctx = {**context(roman, noted=state == "returning"), "latest_customer_message": "x"}
    ctx["history"] = [
        {"role": "customer", "text": "salam"},
        *({"role": "ai", "text": t} for t in recent),
        {"role": "ai", "text": "Hi, I'm pi, an AI from Workzap."},
    ]
    hard = [v for v in constitution.lint(text, ctx) if v.hard]
    assert not hard, (text, [(v.rule, v.message) for v in hard])


def test_the_first_contact_asks_the_opening_question_and_a_returning_owner_resumes() -> None:
    new = smalltalk.reply(Kind.HOW_ARE_YOU, roman=False, state="new", recent=[])
    assert new.endswith("What does your business do?")
    back = smalltalk.reply(Kind.HOW_ARE_YOU, roman=False, state="returning", recent=[])
    assert "where we left off" in back
    urdu = smalltalk.reply(Kind.HOW_ARE_YOU, roman=True, state="new", recent=[])
    assert urdu.endswith("Aap ka business kya kaam karta hai?")


def test_a_reply_never_opens_like_either_of_the_last_two() -> None:
    first = smalltalk.reply(Kind.THANKS, roman=False, state="mid", recent=[])
    second = smalltalk.reply(Kind.THANKS, roman=False, state="mid", recent=[first])
    third = smalltalk.reply(Kind.THANKS, roman=False, state="mid", recent=[first, second])
    heads = [" ".join(t.split()[:2]).casefold() for t in (first, second, third)]
    assert len(set(heads)) == 3


def test_no_human_claims_and_no_scripted_empathy() -> None:
    banned = re.compile(
        r"i'?m (?:so )?sorry|i (?:completely )?understand how|exactly how you feel|"
        r"my day|i was at|i'?m tired|i have (?:a )?(?:family|wife|kids)|"
        r"\bglad\b|\bi'?m (?:well|fine|good)\b|doing well|\bi feel\b|\bi love\b",
        re.IGNORECASE,
    )
    for kind in Kind:
        for roman in (False, True):
            for step in range(6):
                text = smalltalk.reply(kind, roman=roman, state="mid", recent=["x"] * step)
                assert not banned.search(text), text


def test_the_state_comes_from_the_conversation() -> None:
    assert smalltalk.state_of({"history": [], "noted_problems": []}) == "new"
    assert smalltalk.state_of(context(False)) == "mid"
    # pi has spoken in this chat: never "where we left off", even with problems noted
    assert smalltalk.state_of(context(False, noted=True)) == "mid"
    assert smalltalk.state_of({"history": [], "noted_problems": [{"ref": "p"}]}) == "returning"


def chat(**extra) -> dict:
    return {
        "history": [{"role": "ai", "text": "Noted. That sounds costly."}],
        "reply_language": "en",
        **extra,
    }


def test_small_talk_is_allowed_only_when_nothing_is_owed() -> None:
    assert smalltalk.allowed(chat(), "S1_LISTENING")
    assert smalltalk.allowed({"history": [], "reply_language": None}, None)  # a first message
    assert smalltalk.allowed(chat(reply_language="roman_ur"), "S3_NOTED")


@pytest.mark.parametrize(
    "bad",
    [
        {"burst_texts": ["stock runs out every week"]},  # an earlier message was not answered
        {"open_requests": [{"id": 1}]},
        {"pending_handoff": {"status": "open"}},
        {"open_items": ["a quote"]},
        {"open_quote": {"id": 1}},
        {"project_deals": [{"project": "site"}]},
        {"business_disclosure_name": "Acme"},
        {"owner_turn_note": "x"},
        {"handback_notice": True},
        {"check_in_now": True},
        {"team_answer_now": True},
        {"operator_review_required": True},
        {"brief": {"payment_notice_due": True}},
        {"reply_language": "ar"},  # lines are fixed in English and Roman Urdu only
        {"reply_language": "fr"},
        {"history": [{"role": "ai", "text": "Which shop is it?"}]},  # pi asked: "thanks" answers it
        {"history": [{"role": "ai", "text": "Kaun si shop?"}, {"role": "ai", "text": "Which?"}]},
        {"history": [{"role": "ai", "text": "کون سی دکان؟"}]},
    ],
)
def test_small_talk_steps_aside_when_something_is_owed_or_pending(bad: dict) -> None:
    assert not smalltalk.allowed(chat(**bad), "S1_LISTENING")


@pytest.mark.parametrize(
    "state",
    ["S4_SORTED_SUMMARY", "S5_READINESS", "S_BOX_OFFER", "S6_PREPARING", "S8_REVIEW", "S_HOLD"]
    + ["S10_AWAITING_PAYMENT", "S13_IN_BUILD", "X_HUMAN", "X_EMERGENCY", "X_PAUSED"],
)
def test_small_talk_never_runs_outside_the_listening_loop(state: str) -> None:
    assert not smalltalk.allowed(chat(), state)


def test_the_warm_up_owns_a_first_message_when_it_is_on() -> None:
    first = {"history": [], "reply_language": "en", "warmup": {"enabled": True}}
    assert not smalltalk.allowed(first, "S0_NEW")
    assert smalltalk.allowed({**first, "warmup": {"enabled": False}}, "S0_NEW")
    assert smalltalk.allowed(chat(warmup={"enabled": True}), "S1_LISTENING")  # not a first message


def test_any_earlier_message_in_a_burst_blocks_small_talk_even_without_text() -> None:
    # an image or an untranscribed voice note earlier in the burst has no text but is unanswered
    assert not smalltalk.allowed(chat(burst_texts=[""]), "S1_LISTENING")
    assert not smalltalk.allowed(chat(burst_texts=["", ""]), "S1_LISTENING")
    assert smalltalk.allowed(chat(burst_texts=[]), "S1_LISTENING")


@pytest.mark.parametrize(
    "asked",
    [
        "Which shop is it?",
        "Which shop is it? (the one on Mall Road)",
        'Did you mean "the second shop?"',
        "Tell me about the stock. Which shop?  ",
        "کون سی دکان؟",
    ],
)
def test_pis_own_open_question_blocks_small_talk_even_when_bracketed_or_quoted(asked) -> None:
    assert not smalltalk.allowed(chat(history=[{"role": "ai", "text": asked}]), "S1_LISTENING")
