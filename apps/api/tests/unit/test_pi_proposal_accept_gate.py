"""Accepting a proposal in chat makes an order, an invoice and a payment link, so a bare "ok"
is never an acceptance (audit 2026-12-01, medium risk)."""

import pytest

from app.modules.pi.service_conversation import accept_is_clear


@pytest.mark.parametrize(
    "said", ["ok", "OK.", "okay", "hmm", "theek", "theek hai", "acha", "👍", ""]
)
def test_a_bare_acknowledgement_is_not_an_acceptance(said) -> None:
    assert not accept_is_clear(said)


@pytest.mark.parametrize("said", ["no", "nahi", "baad mein dekhte hain", "not now"])
def test_a_no_or_later_is_not_an_acceptance(said) -> None:
    assert not accept_is_clear(said)


@pytest.mark.parametrize(
    "said",
    [
        "haan accept hai",
        "yes I accept the proposal",
        "ok accept kar raha hoon",
        "theek hai, bhej do",
    ],
)
def test_a_clear_acceptance_still_passes(said) -> None:
    assert accept_is_clear(said)
