"""Asked 'can you see my screen?', pi answers from what it really sees: the kind of thing shown,
that it is still looking, that nothing is shared, or (sight off) that it cannot see screens."""

import pytest
from test_pi_room_speech import Manager, build, turn

from app.modules.pi_meetings import room_sight, voice


@pytest.mark.parametrize(
    "text",
    [
        "can you see my screen",
        "what do you see",
        "what's on my screen",
        "kya aap meri screen dekh sakte hain",
        "screen par kya hai",
        "کیا آپ میری سکرین دیکھ رہے ہیں",
        # found live
        "Kya dekh tab ko mujhe batao",
        "kya aap ko dekh rahi hai?",
        "meri screen share dekh pa rahe hain?",
        "batao kya dikh raha hai",
    ],
)
def test_screen_questions_are_found(text) -> None:
    found = voice.control(text, [], "en")
    assert found is not None and found.kind == "screen", text


def test_the_screen_line_says_what_is_seen_without_names_or_numbers() -> None:
    line = voice.screen_line("en", True, "a spreadsheet of customer orders with a status column")
    assert line.startswith("Yes, I can see your screen.") and "spreadsheet" in line
    assert "?" not in line and voice.spoken_rules.broken(line) == ""
    ur = voice.screen_line("ur", True, "an online clothing store")
    assert "clothing store" in ur and "۔" in ur
    assert voice.screen_line("en", True, "") == voice.SCREEN_LINES["looking"]["en"]
    assert voice.screen_line("en", False, "") == voice.SCREEN_LINES["none"]["en"]
    # a note that would break a spoken rule is never read out: pi only says it is looking
    priced = voice.screen_line("en", True, "a page showing a price of 500 rupees")
    assert priced == voice.SCREEN_LINES["looking"]["en"]
    for per_language in voice.SCREEN_LINES.values():
        for text in per_language.values():
            assert "{note}" in text or voice.spoken_rules.broken(text) == ""


def test_a_note_with_numbers_is_still_described_without_them() -> None:
    """Found live: pi looked four times, every note had a number, and pi only said 'give me a
    few seconds'. The numbers are taken out; the kind of thing shown is still said."""
    line = voice.screen_line("en", True, "a Google search for ERP employee tracking, 10 results")
    assert "employee tracking" in line and not any(c.isdigit() for c in line)
    assert line.startswith("Yes, I can see your screen.")
    # a note that is almost only numbers says nothing useful: pi says it is looking
    assert voice.screen_line("en", True, "12 34 56") == voice.SCREEN_LINES["looking"]["en"]


@pytest.mark.parametrize(
    "note",
    [
        "an invoice totalling fifty dollars",
        "a sale banner, 50 percent off",
        "ali's customer orders sheet",
        "a sheet of salaries for the team",
        "ایک دکان کی ویب سائٹ کا صفحہ",
    ],
)
def test_a_note_with_money_words_a_name_or_urdu_script_is_not_read_out(note) -> None:
    """Rule-auditor 2026-11-30: once digits are taken out, these would still leak an amount,
    a discount or a person's name."""
    assert voice.screen_line("en", True, note) == voice.SCREEN_LINES["looking"]["en"]


@pytest.mark.parametrize("text", ["mera bhai dekh raha hai dukaan", "kal main ne film dekhi"])
def test_ordinary_talk_about_seeing_is_not_a_screen_question(text) -> None:
    found = voice.control(text, [], "en")
    assert found is None or found.kind != "screen"


async def ask_screen(sees, state):
    speech, manager, out, session = build(Manager(heard="pi can you see my screen"))
    speech.can_see_screen = sees
    speech.screen = lambda: state
    await speech.on_turn(turn())  # the disclosure
    session.last_spoke_at = None
    await speech.on_turn(turn())
    return manager.tts[-1][0]


async def test_pi_answers_a_screen_question_from_what_it_sees() -> None:
    cannot = await ask_screen(False, (False, ""))  # sight is off in this deployment
    assert cannot == voice.CONTROL_LINES["screen"]["en"]
    assert await ask_screen(True, (False, "")) == voice.SCREEN_LINES["none"]["en"]
    assert await ask_screen(True, (True, "")) == voice.SCREEN_LINES["looking"]["en"]
    seen = await ask_screen(True, (True, "a social media post designer"))
    assert seen.startswith("Yes, I can see your screen.") and "post designer" in seen


def test_the_sight_knows_whether_a_screen_is_being_watched() -> None:
    sight = room_sight.Sight(object(), None, clock=lambda: 0.0)
    assert sight.sharing is False
    sight.sharing = True
    assert sight.sharing is True and sight.current() == ""
