"""T-212 (audit NM3, NM4, NM7): ranking must not drop a short record that merely shares words with a
longer one; a stored profile value must not keep a third party's name; and a failed redaction on
the read side must drop the text, never pass it on unredacted."""

from app.modules.pi import context_memory, memory_block, memory_rank, safety


def rec(text: str, source: str = "facts") -> dict[str, str]:
    return {"source": source, "kind": "fact", "status": "owner_said", "text": text}


# NM3 ---------------------------------------------------------------------------------------------


def test_a_short_record_inside_a_longer_one_is_not_dropped_as_a_duplicate():
    long_one = rec("we sell cakes and cookies and bread to cafes in Lahore every morning")
    short = rec("cakes cookies bread")
    kept = memory_rank.order([long_one, short], "what do we sell")
    assert {r["text"] for r in kept} == {long_one["text"], short["text"]}


def test_the_same_thing_said_twice_is_still_kept_once():
    first = rec("we deliver cakes to cafes in Lahore")
    again = rec("we deliver cakes to cafes in Lahore.")
    kept = memory_rank.order([first, again], "deliver cakes")
    assert len(kept) == 1


# NM7 ---------------------------------------------------------------------------------------------


def test_a_failed_redaction_on_read_drops_the_text_instead_of_passing_it_on(monkeypatch):
    def boom(_text):
        raise RuntimeError("redactor down")

    monkeypatch.setattr(safety, "redact_pii", boom)
    assert context_memory._safe("my card is 4242 4242 4242 4242", 200) == ""


def test_a_working_redaction_still_returns_the_cleaned_text():
    assert context_memory._safe("we sell cakes", 200) == "we sell cakes"


# NM4 ---------------------------------------------------------------------------------------------


def test_a_free_text_profile_value_does_not_keep_a_third_partys_name():
    cleaned = memory_block.clean_value("goal", "my brother Imran runs the second shop")
    assert cleaned is not None and "Imran" not in cleaned and "brother" in cleaned


def test_the_owners_own_name_and_business_name_are_kept_exactly_as_said():
    assert memory_block.clean_value("name", "Mr Khan") == "Mr Khan"
    assert memory_block.clean_value("business_name", "Boss Burgers") == "Boss Burgers"
    assert memory_block.clean_value("business_name", "Uncle Chips") == "Uncle Chips"
    assert memory_block.clean_value("business_name", "Khan Sahab Traders") == ("Khan Sahab Traders")


def test_a_plain_profile_value_is_unchanged():
    assert memory_block.clean_value("business_type", "bakery") == "bakery"


# NM4 (summary) -----------------------------------------------------------------------------------


def test_a_conversation_summary_keeps_a_third_party_as_a_role_not_a_name():
    from app.modules.pi.service_conversation import clean_summary

    kept = clean_summary("They run two bakeries; their brother Imran manages the second one.")
    assert "Imran" not in kept
    assert "brother" in kept


def test_a_conversation_summary_is_still_redacted_for_contact_details():
    from app.modules.pi.service_conversation import clean_summary

    kept = clean_summary("Call them on 0300 1234567 or mail ayesha@example.com")
    assert "1234567" not in kept and "ayesha@example.com" not in kept


def test_a_business_type_keeps_a_third_party_as_a_role_but_ordinary_types_are_unchanged():
    kept = memory_block.clean_value("business_type", "my uncle Bilal's workshop")
    assert kept is not None and "Bilal" not in kept and "uncle" in kept
    for plain in ("bakery", "garment shop", "mobile repair shop", "cloud kitchen"):
        assert memory_block.clean_value("business_type", plain) == plain
