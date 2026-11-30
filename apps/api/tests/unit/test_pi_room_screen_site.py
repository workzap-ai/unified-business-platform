"""Asked for the URL, name or logo on a shared screen, pi answers honestly from code (found live,
room 5307e051: "yes, I can see the URL", then "I did not see the URL")."""

import pytest

from app.modules.pi_meetings import voice
from app.modules.pi_meetings.room_screen_research import public_site


@pytest.mark.parametrize(
    "heard",
    [
        "Platform ka naam batao.",
        "mujhe batao is platform ka URL kya jo aap ko dikh raha hai?",
        "naam kya dashboard ka? Logo pe kya likha hai?",
        "screen par kya likha hua hai",
        "what is the website on my screen called",
    ],
)
def test_name_url_and_logo_questions_are_answered_by_code(heard) -> None:
    found = voice.control(heard, [], "ur")
    assert found is not None and found.kind == "site", heard


@pytest.mark.parametrize("heard", ["aap ki dukaan ka naam kya hai", "mera naam Hassan hai"])
def test_ordinary_name_talk_is_not_a_screen_question(heard) -> None:
    found = voice.control(heard, [], "ur")
    assert found is None or found.kind != "site"


def test_the_answer_names_the_public_site_or_says_honestly_it_does_not_read_text() -> None:
    line = voice.site_line("en", True, "a dashboard of daily sales and stock", "workzap.ai")
    # the brand, never the domain: a spoken link breaks R-ROOM-05
    assert line.startswith("It looks like Workzap.") and ".ai" not in line and "?" not in line
    kind = voice.site_line("en", True, "a dashboard of daily sales and stock", "")
    assert "don't read names" in kind and "dashboard of daily sales" in kind
    assert kind.count("It looks like") == 1
    assert voice.site_line("en", False, "", "") == voice.SITE_LINES["none"]["en"]
    # Urdu: feminine for the women agents, masculine for pi
    assert "پڑھ سکتی" in voice.site_line("ur", False, "", "", "presentation_coach")
    assert "پڑھ سکتا" in voice.site_line("ur", False, "", "", "pi")
    for lines in voice.SITE_LINES.values():
        for text in lines.values():
            assert "{" in text or voice.spoken_rules.broken(text) == ""


def test_only_the_registered_domain_is_ever_said() -> None:
    assert public_site("nori.workzap.ai") == "workzap.ai"
    assert public_site("https://clientco.slack.com/x") == "slack.com"
    assert public_site("none") == "" and public_site("localhost") == ""


@pytest.mark.parametrize(
    "said, claims",
    [
        ("Ji haan, main aap ki screen par platform ka URL dekh raha hoon.", True),
        ("I can see the logo on your dashboard.", True),
        ("Main screen par likha hua naam nahi parhta.", False),
        ("Main ne URL nahi dekha.", False),
        ("Aap ki dukaan ka naam kya hai?", False),
    ],
)
def test_a_reply_claiming_to_see_text_on_screen_is_refused(said, claims) -> None:
    assert voice.claims_screen_text(said) is claims


def test_the_join_name_is_spoken_but_not_stored() -> None:
    line = voice.late_opening("en", "presentation_coach", "Hassan")
    assert "Hassan" in line
    kept = voice.without_name(line, "Hassan")
    assert "Hassan" not in kept and kept.startswith("Hi, I'm Presentation Coach")
    assert voice.without_name(line, "") == line
