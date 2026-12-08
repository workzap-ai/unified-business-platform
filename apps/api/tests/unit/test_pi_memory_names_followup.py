"""T-217: third-party names already stored (old profile rows, old summaries) are cleaned on the way
back to the model; `role` gets the protection of the other free-text keys; and the owner's own
name is kept as they said it ("Dr Ahmed" stays)."""

import pytest

from app.modules.pi import ledger, memory_block

# Old rows are read back through the same protection -----------------------------------------------


def test_an_old_free_text_row_is_cleaned_when_it_is_read_back():
    value = memory_block.read_value("goal", "my brother Imran should run the second shop")
    assert "Imran" not in value and "brother" in value


def test_an_old_identity_row_is_read_back_exactly_as_stored():
    assert memory_block.read_value("name", "Mr Khan") == "Mr Khan"
    assert memory_block.read_value("business_name", "Boss Burgers") == "Boss Burgers"
    assert memory_block.read_value("location", "Khan Market, Lahore") == "Khan Market, Lahore"


def test_an_old_summary_of_the_last_visit_is_cleaned_when_it_is_read_back():
    note = memory_block._last_time("They run two bakeries; their brother Imran manages the second.")
    assert "Imran" not in note and "brother" in note


# role and the ledger's main_product ---------------------------------------------------------------


def test_a_role_keeps_a_third_party_as_a_role_but_an_ordinary_role_is_unchanged():
    kept = memory_block.clean_value("role", "my brother Imran manages it")
    assert kept is not None and "Imran" not in kept
    for plain in ("owner", "sales manager", "accountant", "Founder & CEO"):
        assert memory_block.clean_value("role", plain) == plain


def test_a_stated_main_product_does_not_keep_a_third_partys_name():
    said = "we mostly sell my uncle Bilal's mithai"
    kept = ledger.accept("main_product", "my uncle Bilal's mithai", said)
    assert kept is None or "Bilal" not in kept


def test_an_ordinary_stated_main_product_is_still_accepted():
    assert ledger.accept("main_product", "mithai", "we mostly sell mithai") == "mithai"


# the owner's own name -----------------------------------------------------------------------------


@pytest.mark.parametrize("own", ["Dr Ahmed", "Prof Sara", "Mr Khan", "Ayesha"])
def test_the_owners_own_name_is_kept_as_they_said_it(own):
    assert memory_block.clean_value("name", own) == own


def test_contact_details_in_a_name_are_still_refused():
    assert memory_block.clean_value("name", "Ahmed 0300 1234567") is None
    assert memory_block.clean_value("name", "ahmed@example.com") is None


@pytest.mark.parametrize(
    "someone_else",
    ["my wife Sara", "patient Ayesha Khan", "manager Bilal", "my doctor Ahmed"],
)
def test_a_third_party_introduced_by_a_role_is_never_stored_as_the_owners_name(someone_else):
    kept = memory_block.clean_value("name", someone_else)
    assert kept is None


def test_the_extracted_profile_name_goes_through_the_same_gate():
    from app.modules.pi import service_conversation as sc

    assert sc.safe_profile({"name": "my wife Sara", "role": "owner"}) == {
        "name": "",
        "role": "owner",
    }
    assert sc.safe_profile({"name": "Dr Ahmed"})["name"] == "Dr Ahmed"
    assert sc.merge_profile({"name": "Ayesha"}, sc.safe_profile({"name": "my wife Sara"})) == {
        "name": "Ayesha"
    }
