"""NC6: small-talk phrases that were missed (Roman Urdu 'kaisa ho', 'kya chal raha hai', 'ok
thanks'). The match stays whole-message and conservative: anything with more in it is not small
talk."""

import pytest

from app.modules.pi import smalltalk
from app.modules.pi.smalltalk import Kind


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("kaisa ho", Kind.HOW_ARE_YOU),
        ("kesa ho bhai", Kind.HOW_ARE_YOU),
        ("aap kaisa hain", Kind.HOW_ARE_YOU),
        ("aaj kya chal rha hai?", Kind.HOW_ARE_YOU),
        ("aaj kya chal raha hai", Kind.HOW_ARE_YOU),
        ("ok thanks", Kind.THANKS),
        ("okay thank you", Kind.THANKS),
        ("acha shukriya", Kind.THANKS),
        ("theek hai shukriya", Kind.THANKS),
    ],
)
def test_missed_social_phrases_are_small_talk(text, kind):
    assert smalltalk.classify(text) is kind


@pytest.mark.parametrize(
    "text",
    [
        "kesa hai ye product",  # about something, not 'how are you'
        "kaisa hai",  # no subject: could be anything
        "kya chal raha hai mere order ka",  # has business content
        "ok",  # an acknowledgement is not thanks
        "ok thanks, send the quote",  # a second request
        "ok thanks 5000",  # a number
        "kya chal raha hai",  # a status chase on a job, kept with the model
        "kaisa ho, mera order kahan hai",  # second topic
        "theek hai",  # bare agreement stays with the model
    ],
)
def test_nearby_messages_are_not_small_talk(text):
    assert smalltalk.classify(text) is None


def test_a_roman_urdu_small_talk_turn_is_stored_as_roman_urdu():
    from app.modules.pi import service_conversation as sc

    turn = sc.small_talk_turn(
        Kind.THANKS, {"reply_language": "roman_ur", "history": [{"role": "ai", "text": "Hi."}]}
    )
    assert turn is not None and turn.language == "roman_ur"
    english = sc.small_talk_turn(
        Kind.THANKS, {"reply_language": "en", "history": [{"role": "ai", "text": "Hi."}]}
    )
    assert english is not None and english.language == "en"
