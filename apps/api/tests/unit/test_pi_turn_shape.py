import pytest

from app.modules.pi import turn_intent, turn_shape


@pytest.mark.parametrize("label", ["greeting", "casual", "complaint", "correction", "continuation"])
def test_every_labelled_turn_gets_one_note_that_keeps_the_rules(label):
    text = turn_shape.note(label)
    assert "Every rule still applies" in text and text.endswith("rule.")
    assert len(text) < 520  # one short instruction, not a prompt
    low = text.lower().replace("no prices", "")  # a ban on prices is fine, a mention is not
    assert "price" not in low and "discount" not in low


def test_a_new_topic_or_unknown_label_gets_no_note():
    assert turn_shape.note("new_topic") == "" and turn_shape.note("nonsense") == ""


def test_the_notes_never_tell_pi_to_break_a_rule():
    for text in turn_shape.SHAPES.values():
        low = text.lower()
        assert "two question" not in low and "ignore" not in low and "skip" not in low


@pytest.mark.parametrize(
    ("said", "label"),
    [
        ("hi", "greeting"),
        ("ok bye", "casual"),
        ("this is the worst service, nobody replied", "complaint"),
        ("no, I meant the Lahore shop", "correction"),
        ("we sell mobile covers", "new_topic"),
    ],
)
def test_the_label_to_note_path_end_to_end(said, label):
    got = turn_intent.classify(said).label
    assert got == label
    assert bool(turn_shape.note(got)) == (label != "new_topic")


def test_no_note_on_the_first_reply_so_the_disclosure_opening_is_untouched():
    for label in turn_shape.SHAPES:
        assert turn_shape.note(label, first_reply=True) == ""


def test_the_ask_and_move_on_notes_wait_for_a_listening_flow():
    for label in ("greeting", "casual", "continuation"):
        assert turn_shape.note(label, listening=False) == ""
    assert turn_shape.note("complaint", listening=False)  # a complaint is always met
    assert turn_shape.note("correction", listening=False)


def test_the_correction_note_keeps_names_and_figures_out():
    text = turn_shape.note("correction")
    assert "never names" in text and "no prices or figures" in text
