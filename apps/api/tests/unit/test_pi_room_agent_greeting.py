"""The first words in a room: the agent's own name, its voice's gender in Urdu, the person's
name when known, and how they are (owner, 2026-11-30: a Presentation Coach room said
"main pi hoon ... main sun raha hoon" and stopped)."""

from types import SimpleNamespace

import pytest

from app.modules.pi_meetings import agent_voices, spoken_rules, voice
from app.modules.pi_meetings.room_agent_sdk import _shown_name, name_lookup


def test_a_built_in_agent_says_its_own_name_and_asks_how_they_are() -> None:
    line = voice.late_opening("ur", "presentation_coach", "Hassan")
    assert "Presentation Coach" in line and "pi" not in line.split()
    assert "Hassan" in line and line.endswith("؟")
    assert "Workzap کی AI" in line  # a woman: feminine
    assert "AI" in line  # the disclosure stays in the first words
    # the join name is known (passed as seen); without it the name check would refuse it
    assert spoken_rules.broken(line, "Hassan Presentation Coach") == ""
    no_name = voice.late_opening("ur", "presentation_coach", "")
    assert "Presentation Coach" in no_name and "؟" in no_name
    assert spoken_rules.broken(no_name, "Presentation Coach") == ""


def test_a_man_agent_and_pi_speak_in_the_masculine() -> None:
    assert "Workzap کا AI" in voice.late_opening("ur", "sales_coach", "")
    assert "Workzap کا AI" in voice.late_opening("ur", "pi", "")
    assert "I'm pi, an AI" in voice.late_opening("en", "pi", "")


def test_the_opening_uses_the_agent_and_the_name_and_ends_with_one_question() -> None:
    line = voice.opening(language="en", agent_key="presentation_coach", person="Ayesha")
    assert line.startswith("Hi Ayesha, I'm Presentation Coach, an AI")
    assert line.count("?") == 1 and line.endswith("?")
    # pi with no known name keeps its usual opening
    assert voice.opening(language="en") == voice.opening(language="en", agent_key="pi")


@pytest.mark.parametrize(
    "display, name",
    [
        ("Muhammad Hassan Akram", "Hassan"),
        ("ayesha khan", "Ayesha"),
        ("M. Bilal", "Bilal"),
        ("guest123", ""),
        ("someone@example.com", ""),
        ("", ""),
    ],
)
def test_the_name_to_greet_by(display, name) -> None:
    assert voice.first_name(display) == name


def test_the_women_agents_also_reply_in_the_feminine() -> None:
    assert "sun rahi hoon" in agent_voices.character_for("presentation_coach")
    assert "sun rahi hoon" not in agent_voices.character_for("sales_coach")
    assert agent_voices.voice_for("presentation_coach") == "coral"


def test_the_join_name_is_read_from_the_participant_and_used_only_for_a_lone_guest() -> None:
    assert _shown_name(SimpleNamespace(participant=SimpleNamespace(name=" Hassan "))) == "Hassan"
    assert _shown_name(SimpleNamespace(name="")) == ""
    names = {"g_1": "Hassan"}
    name_of = name_lookup(names)
    assert name_of("g_1") == "Hassan" and name_of("") == "Hassan"
    names["g_2"] = "Sara"
    assert name_of("") == ""  # two guests: nobody is greeted by a name


def test_a_built_in_agent_is_told_who_it_is_and_what_it_does() -> None:
    """Found live: asked "aap ka kaam kya hai?", a Presentation Coach gave pi's line."""
    who = agent_voices.identity_for("presentation_coach")
    assert "Presentation Coach" in who and "not pi" in who and "presentation" in who
    assert agent_voices.identity_for("pi") == "" and agent_voices.identity_for("custom-1") == ""
    for key in agent_voices.TITLES:
        assert key in agent_voices.ROLES


def test_a_short_closing_question_keeps_its_own_piece_of_audio() -> None:
    """Found live: one long Urdu line in one speech call lost its closing question. With the stream
    upgrade the question gets its own piece (off by default: one call per line, as before)."""
    from app.modules.pi_meetings.room_speech import split_sentences

    line = voice.late_opening("ur", "presentation_coach", "")
    parts = split_sentences(line)
    assert len(parts) >= 2 and parts[-1].endswith("؟") and len(parts[-1]) < len(line) // 2
