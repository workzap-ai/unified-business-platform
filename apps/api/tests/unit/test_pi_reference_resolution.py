"""Reference resolution: "that project" points at a noted problem, or pi asks which one."""

import pytest

from app.modules.pi import reference

ONE = [{"ref": "a1", "title": "Stock counting takes two days", "status": "noted"}]
TWO = [
    {"ref": "a1", "title": "Stock counting takes two days", "status": "noted", "user_words": []},
    {"ref": "b2", "title": "Customers forget to pay invoices", "status": "noted", "user_words": []},
]


def test_no_referring_phrase_means_no_hint() -> None:
    assert reference.resolve("how many shops do you suggest", ONE) is None
    assert reference.hint(None) == ""


def test_nothing_noted_means_no_hint_so_pi_never_pretends_to_remember() -> None:
    assert reference.resolve("about that project we discussed", []) is None
    assert reference.resolve("about that project we discussed", None) is None


@pytest.mark.parametrize(
    "said",
    [
        "can we go back to that problem",
        "the project we discussed earlier",
        "wo wala masla dobara dekhein",
        "jo humne pehle baat ki thi uska kya hua",
        "in our previous session you said something",
        "pichli baar ki baat yaad hai",
    ],
)
def test_referring_phrases_in_english_and_roman_urdu_are_recognised(said) -> None:
    found = reference.resolve(said, ONE)
    assert found is not None
    assert found.candidates == (("a1", "Stock counting takes two days"),)


def test_a_single_noted_problem_with_no_shared_words_is_only_a_possible_match() -> None:
    found = reference.resolve("that problem again", ONE)
    assert found is not None and not found.certain
    text = reference.hint(found)
    assert '"Stock counting takes two days"' in text and "only if it fits" in text
    assert "never claim a past conversation" in text and "do not ask" not in text


def test_the_owners_own_words_make_one_problem_certain() -> None:
    found = reference.resolve("that problem with the stock counting again", ONE)
    assert found is not None and found.certain
    text = reference.hint(found)
    assert "most likely means" in text and "unless their message says otherwise" in text


@pytest.mark.parametrize(
    "said",
    [
        "This app crashes every morning",
        "Can you give us one month?",
        "I want to open the other shop",
        "I run this business from home",
        "this one time the till froze",
        "last time I ordered it was late",
    ],
)
def test_ordinary_sentences_are_not_a_reference(said) -> None:
    assert reference.resolve(said, ONE) is None
    assert reference.resolve(said, TWO) is None


def test_overlap_with_the_owners_words_picks_one_of_two() -> None:
    found = reference.resolve("that problem with the invoices, they still forget", TWO)
    assert found is not None and found.certain
    assert found.candidates[0][0] == "b2"


def test_two_candidates_and_no_overlap_asks_one_question_naming_them() -> None:
    found = reference.resolve("that problem we discussed", TWO)
    assert found is not None and not found.certain
    text = reference.hint(found)
    assert "Stock counting" in text and "Customers forget" in text
    assert "one short question" in text and "last sentence" in text
    assert "never claim a past conversation" in text


def test_a_dropped_problem_is_not_a_target() -> None:
    noted = [{**ONE[0], "status": "dropped"}]
    assert reference.resolve("that problem again", noted) is None


def test_candidates_are_capped_and_titles_clipped() -> None:
    many = [{"ref": str(i), "title": "x" * 200 + str(i), "status": "noted"} for i in range(6)]
    found = reference.resolve("that problem", many)
    assert found is not None and len(found.candidates) == reference.MAX_CANDIDATES
    assert all(len(title) <= reference.MAX_TITLE for _, title in found.candidates)


def test_a_title_without_text_is_ignored() -> None:
    assert reference.resolve("that problem", [{"ref": "z", "title": "  "}]) is None


def test_the_system_line_says_it_is_data_below_every_rule() -> None:
    assert "data, below every rule" in reference.SYSTEM_LINE


@pytest.mark.parametrize(
    ("rules", "expected"),
    [
        (None, False),
        ({}, False),
        ({"brain": {}}, False),
        ({"brain": {"reference_hints": "true"}}, False),
        ({"brain": {"reference_hints": 1}}, False),
        ({"brain": {"reference_hints": True}}, True),
    ],
)
def test_it_is_off_unless_the_flag_is_exactly_true(rules, expected) -> None:
    assert reference.enabled(rules) is expected


# --- second review round (2026-12-08) -----------------------------------------------------------

FILLER = [
    {
        "ref": "a1",
        "title": "Customer follow-up is missed",
        "status": "noted",
        "user_words": ["I have no staff for follow-up"],
    },
    {
        "ref": "b2",
        "title": "Online store is slow",
        "status": "noted",
        "user_words": ["we need a better site"],
    },
]


def test_a_stray_filler_word_never_makes_a_reference_certain() -> None:
    found = reference.resolve("can you tell me what that project would cost", FILLER)
    assert found is not None and not found.certain
    assert len(found.candidates) == 2
    roman = reference.resolve("wo masla jo mera hai mujhe batao", FILLER)
    assert roman is not None and not roman.certain


def test_a_word_from_the_title_makes_it_certain() -> None:
    found = reference.resolve("that problem with the online store again", FILLER)
    assert found is not None and found.certain and found.candidates[0][0] == "b2"


@pytest.mark.parametrize(
    "said",
    [
        "yeh meri pehli baar hai",
        "pehli baat yeh hai ke order late tha",
        "pichli baar order late aya tha",
        "my last conversation with the supplier went badly",
        "I saw that app called Calm and want tracking like it",
        "that shop from Karachi sells shoes",
    ],
)
def test_first_time_last_time_and_new_things_are_not_references(said) -> None:
    assert reference.resolve(said, FILLER) is None


# --- third review round (2026-12-08) ------------------------------------------------------------


@pytest.mark.parametrize(
    "said",
    [
        "that project will take two weeks",
        "that project, how will I pay for it",
        "wo project, my customers are waiting",
    ],
)
def test_one_generic_title_word_never_makes_a_reference_certain(said) -> None:
    found = reference.resolve(said, TWO)
    assert found is not None and not found.certain


def test_two_title_words_make_it_certain() -> None:
    found = reference.resolve("that problem, the stock counting still takes ages", TWO)
    assert found is not None and found.certain and found.candidates[0][0] == "a1"


@pytest.mark.parametrize(
    "said",
    [
        "I heard that business is slow",
        "I think that idea is great",
        "I know that problem exists everywhere",
        "my last conversation about the supplier went badly",
        "the last session of the course ended",
        "wo kaam nahi kar raha",
    ],
)
def test_a_conjunction_that_and_other_ordinary_uses_are_not_references(said) -> None:
    assert reference.resolve(said, TWO) is None


def test_a_real_reference_after_a_conjunction_is_still_found() -> None:
    found = reference.resolve("I think that problem we discussed is the main one", TWO)
    assert found is not None
