from app.modules.pi_meetings.room_heard import CUT_MARK, heard_text

PARTS = ["We can look at your stock first.", "Then the weekly count.", "Does that sound right?"]


def test_a_reply_that_played_in_full_is_unchanged():
    assert heard_text(PARTS, 3, 0.0) == " ".join(PARTS)
    assert heard_text(["One line."], 1, 0.0) == "One line."


def test_a_cut_keeps_whole_parts_and_a_share_of_the_next_in_whole_words():
    assert heard_text(PARTS, 1, 0.5) == f"We can look at your stock first. Then the{CUT_MARK}"
    assert heard_text(PARTS, 0, 0.5) == f"We can look{CUT_MARK}"


def test_nothing_heard_gives_nothing():
    assert heard_text(PARTS, 0, 0.0) == ""
    assert heard_text(PARTS, 0, 0.05) == ""


def test_the_question_that_was_never_heard_is_not_kept():
    cut = heard_text(PARTS, 2, 0.0)
    assert "Does that sound right" not in cut and cut.endswith(CUT_MARK)


def test_out_of_range_input_never_raises():
    assert heard_text(PARTS, 99, 5.0) == " ".join(PARTS)
    assert heard_text(PARTS, -3, -1.0) == ""
    assert heard_text([], 0, 0.5) == ""
