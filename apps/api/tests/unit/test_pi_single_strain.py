"""NC4: 'Feeling first' (spec 17.2) for a turn of ONE message, reconciled with the scripted-empathy
rule (FAKE_EMPATHY) so the two never ask for opposite things."""

from app.modules.pi import constitution, turn_coverage

SAID = "I am so tired of chasing payments from my customers every week"


def _strain(reply, texts=(SAID,), **kw):
    return turn_coverage.skipped_strain(reply, list(texts), single=True, **kw)


def test_one_strained_message_needs_an_acknowledgement_in_the_first_sentence():
    assert _strain("Which customers pay late?") == SAID
    assert _strain("That sounds exhausting. Which customers pay late?") is None
    assert _strain("That's a lot to carry. Who pays late?") is None


def test_a_single_message_is_not_checked_unless_asked():
    assert turn_coverage.skipped_strain("Which customers pay late?", [SAID]) is None


def test_a_very_short_strain_message_is_left_alone():
    assert _strain("Okay.", ["so tired"]) is None


def test_scripted_empathy_is_not_an_acknowledgement():
    scripted = "I completely understand. Which customers pay late?"
    assert _strain(scripted) is None  # without the list it would pass
    assert _strain(scripted, scripted=constitution.FAKE_EMPATHY) == SAID


def test_the_rewrite_reason_asks_for_their_own_terms_not_a_script():
    reason = turn_coverage.coverage_problem(
        "Which customers pay late?", [SAID], single_strain=True, scripted=constitution.FAKE_EMPATHY
    )
    assert reason and "in their terms" in reason


def test_a_reply_that_acknowledges_in_their_terms_passes_the_linter_and_the_check():
    reply = "Chasing payments every week wears you down. Which customers pay late?"
    assert _strain(reply, scripted=constitution.FAKE_EMPATHY) is None
    assert not [
        v
        for v in constitution.lint(
            reply, {"history": [{"role": "ai", "text": "Hi, I am pi, an AI."}]}
        )
        if v.hard
    ]


def test_the_acknowledgement_may_come_in_the_second_sentence_for_one_message():
    # sentence one is owned by another rule (the AI line, a yes or no, a stated limit)
    reply = "I'm an AI. That sounds exhausting. Which customers pay late?"
    assert _strain(reply, scripted=constitution.FAKE_EMPATHY) is None


def test_ordinary_business_words_are_not_an_acknowledgement():
    for reply in (
        "We carry stock for that. Which customers pay late?",
        "A rough estimate is fine. Which customers pay late?",
        "Heavy machinery is covered. Which customers pay late?",
    ):
        assert _strain(reply) == SAID


def test_one_business_fact_word_is_not_strain_for_a_single_message():
    said = "Customers disappear after I send the price every single time"
    assert _strain("Which customers go quiet?", texts=(said,)) is None
    # a burst still uses the full list, as before
    assert turn_coverage.skipped_strain("Which customers go quiet?", [said, "ok"]) == said


def test_a_curly_apostrophe_does_not_hide_scripted_empathy():
    reply = "I\u2019m so sorry to hear that. Which customers pay late?"
    assert _strain(reply, scripted=constitution.FAKE_EMPATHY) == SAID


def _turn(**kw):
    from app.modules.pi import service_conversation as sc

    turn = sc.ServiceTurn(reply="Which customers pay late?")
    for key, value in kw.items():
        setattr(turn, key, value)
    return sc, turn


def _ctx(**kw):
    base = {
        "pi_mode": "brain",
        "latest_customer_message": SAID,
        "flow": {"state": "S1_LISTENING"},
    }
    return {**base, **kw}


def test_the_wiring_asks_for_a_rewrite_in_the_listening_loop_only():
    sc, turn = _turn()
    assert sc.feeling_first_problem(turn, _ctx())
    assert sc.feeling_first_problem(turn, _ctx(pi_mode="")) is None
    assert sc.feeling_first_problem(turn, _ctx(flow={"state": "S6_OFFER"})) is None


def test_the_wiring_leaves_handoffs_and_ai_questions_alone():
    sc, turn = _turn(request_human=True)
    assert sc.feeling_first_problem(turn, _ctx()) is None
    sc, turn = _turn()
    ai = "Are you a bot? I am so tired of chatbots that never listen to me"
    assert sc.feeling_first_problem(turn, _ctx(latest_customer_message=ai)) is None


def test_the_rewrite_request_for_one_message_keeps_a_first_sentence_that_another_rule_owns():
    reason = turn_coverage.coverage_problem("Which customers pay late?", [SAID], single_strain=True)
    assert reason and "first two sentences" in reason and "AI line" in reason
    burst = turn_coverage.coverage_problem("Which customers pay late?", [SAID, "ok"])
    assert burst and "first sentence" in burst
