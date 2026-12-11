"""Identity baseline: which spellings of one phone number meet as the same customer.

International forms all normalise to one value, so a WhatsApp number and a number typed by staff
meet. A local form without a country code does not, and cannot without a default country per
workspace: that is a known gap, pinned here so a fix is noticed (the xfail turns into a pass)."""

import pytest

from app.modules.customers.schemas import normalize_phone
from app.modules.pi.evalkit import baselines


@pytest.mark.parametrize("value", baselines.PHONE_INTERNATIONAL)
def test_international_spellings_meet(value):
    assert normalize_phone(value) == baselines.PHONE_TARGET


@pytest.mark.xfail(reason="no default country: a local number cannot be completed", strict=True)
@pytest.mark.parametrize("value", baselines.PHONE_LOCAL)
def test_local_spellings_meet(value):
    assert normalize_phone(value) == baselines.PHONE_TARGET
