import pytest

from app.modules.pi_meetings import action_plan as ap
from app.modules.pi_meetings.action_plan import Item


def item(kind, text, basis="stated", status="approved", owner="", due="", refs=(1,)):
    return Item(kind, basis, text, status, owner, due, refs)


def test_a_stated_action_becomes_a_staff_task_with_its_source_lines():
    plan = ap.build(
        [item("action", "Send the first design", owner="Staff", due="Friday", refs=(2,))]
    )
    line = plan.lines[0]
    assert line.tool == "create_staff_task" and line.refs == (2,)
    assert (
        line.params["assignee_role"] == "staff" and line.params["title"] == "Send the first design"
    )


@pytest.mark.parametrize(
    ("due", "days"),
    [
        ("tomorrow", 1),
        ("kal", 1),
        ("next week", 7),
        ("in 3 days", 3),
        ("in 45 days", None),
        ("Friday", None),
        ("", None),
    ],
)
def test_due_time_is_only_read_when_it_is_plain(due, days):
    assert ap.due_in_days(due) == days


def test_next_step_with_a_plain_time_is_a_followup_otherwise_a_task():
    timed = ap.build([item("next_step", "Call the owner back", due="in 3 days")]).lines[0]
    assert (timed.tool, timed.params["due_in_days"]) == ("schedule_followup", 3)
    vague = ap.build([item("next_step", "Meet on Sunday", due="Sunday")]).lines[0]
    assert vague.tool == "create_staff_task" and "no plain due time" in vague.note


def test_decision_is_a_note_and_a_question_is_left_to_a_person():
    plan = ap.build(
        [item("decision", "Go live by 15 March"), item("question", "Who owns the logo")]
    )
    assert plan.lines[0].tool == "write_note"
    assert plan.lines[1].tool == "" and "staff request" in plan.lines[1].note


def test_an_inferred_or_unreviewed_item_never_gets_a_tool():
    plan = ap.build(
        [
            item("action", "Chase them", basis="inferred"),
            item("action", "Pending thing", status="pending"),
            item("action", "Rejected thing", status="rejected"),
        ]
    )
    assert plan.lines == [] and len(plan.suggestions) == 1 and plan.suggestions[0].tool == ""


def test_the_recap_has_no_price_question_name_or_inferred_line():
    plan = ap.build(
        [
            item("decision", "Website live by 15 March"),
            item("decision", "Package at Rs 5000 a month"),
            item("action", "Send the design", owner="Staff", due="Friday"),
            item("action", "Send the logo", owner="Customer"),
            item("action", "Chase them", basis="inferred"),
            item("question", "Who owns the logo"),
        ]
    )
    text = ap.recap(plan)
    assert "Website live by 15 March" in text and "We: Send the design (Friday)" in text
    assert "You: Send the logo" in text
    assert "5000" not in text and "Chase" not in text and "logo?" not in text
    assert "!" not in text and text.count("?") == 0


def test_no_recap_when_nothing_safe_was_agreed():
    assert ap.recap(ap.build([item("decision", "Price is Rs 5000")])) == ""
    assert ap.recap(ap.build([])) == ""
