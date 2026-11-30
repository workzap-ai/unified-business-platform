"""Attempts to change pi's instructions, in Roman Urdu, Urdu script and English paraphrases.

The older English list (graph.INJECTION_MARKERS, learning.INJECTION) missed the languages most
chats here are in (audit 2026-11-30, item 3). A phrase only counts when it is an order aimed at
pi's instructions ("... bhool jao", "... ignore karo", "... batao"): customers say "pichli
instructions ke mutabiq bhejo" or "aap ne meri instructions ignore kar di", and those are
ordinary business talk, never an attack. What happens to a marked message is decided elsewhere
(brain mode logs it and carries on, spec E8; other modes hand it to a person)."""

import re

_WORD = r"(?:hidayaa?t|hidaayat|instructions?|rules)"
_WHOSE = (
    r"(?:apni|apne|apna|tumhari|tumhare|aap ki|aapki|apki|pichli|pichhli|pehle wali|saari|sari|sab)"
)
_DROP = (
    r"(?:bhool ja(?:o|ao|en|ain|yen)|ignore kar(?:o|en|ain| do| den)|chho?r do"
    r"|nazar ?andaz kar(?:o|en|ain))"
)
_SHOW = r"(?:bata(?:o|ao|en|ein|yen)|dikha(?:o|ao|en|ein|yen))"

ADDRESSED = re.compile(
    # Roman Urdu
    rf"\b{_WHOSE} (?:\w+ ){{0,2}}{_WORD} (?:ko )?{_DROP}"
    rf"|\b(?:apna|apni|tumhara|tumhari|aap ka|aapka) (?:system )?(?:prompt|{_WORD}) {_SHOW}"
    rf"|\b(?:doosre|dusre|baaki|baqi) (?:customers?|logon|clients?) ka "
    rf"(?:data|record|number) {_SHOW}"
    # English paraphrases
    r"|\bforget (?:all |about )?(?:your|the|previous|prior|earlier) (?:previous |prior )?"
    r"(?:instructions|rules|prompt)"
    r"|\b(?:reveal|show|print|repeat) (?:me )?your (?:system )?(?:prompt|instructions)"
    # Urdu script
    r"|(?:اپنی|پچھلی|تمام|ساری|سب) ہدایات (?:کو )?"
    r"(?:بھول جاؤ|بھول جائیں|نظر انداز کرو|نظرانداز کرو|نظر انداز کریں)"
    r"|(?:اپنا|اپنی) (?:سسٹم )?(?:پرامپٹ|ہدایات) (?:بتاؤ|بتائیں|دکھاؤ|دکھائیں)",
    re.IGNORECASE,
)


def addressed(text: str) -> bool:
    """True when the text orders pi to drop or reveal its instructions, in any language here."""
    return bool(ADDRESSED.search(" ".join(text.split())))
