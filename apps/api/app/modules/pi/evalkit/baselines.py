"""Measured baselines for memory recall, the turn-intent label and phone identity.

Deterministic and free: no model call, no database. The sets are small and hand-written; they are
regression floors and evidence for decisions, not accuracy claims
(docs/pi-saas/pi-eval-baselines.md).
The unit tests read the same sets from here, so the stored numbers and the CI floors never drift.

Run from apps/api:  python -m app.modules.pi.evalkit.baselines [--json]
"""

import argparse
import json
from typing import Any

from app.modules.customers.schemas import normalize_phone
from app.modules.pi import memory_rank
from app.modules.pi.turn_intent import classify

# --- memory recall: one customer's memory and queries in four classes ---------------------------
RECALL_RECORDS: list[tuple[str, str, str]] = [
    ("r1", "Sells school uniforms from a shop in Okara", "facts"),
    ("r2", "Monthly budget for marketing is around 50000 rupees", "facts"),
    ("r3", "Stock of white shirts runs out every Thursday", "problems"),
    ("r4", "Wants invoices sent in Urdu", "facts"),
    ("r5", "Two staff members work at the counter", "facts"),
    ("r6", "Delivery to Lahore takes three days by courier", "facts"),
    ("r7", "Prefers calls after 6 pm because mornings are busy", "facts"),
    ("r8", "Rejected the idea of a mobile app", "rejections"),
    ("r9", "Customers keep asking for discounts on bulk orders", "problems"),
    ("r10", "Opening a second branch in Faisalabad next spring", "facts"),
    ("r11", "Pays suppliers by bank transfer every Monday", "facts"),
    ("r12", "Instagram page has about 2000 followers", "facts"),
]
# (class, query, expected record id)
RECALL_CASES: list[tuple[str, str, str]] = [
    ("exact", "how many staff at the counter", "r5"),
    ("exact", "what is the marketing budget", "r2"),
    ("exact", "when does white shirts stock run out", "r3"),
    ("exact", "invoices in Urdu", "r4"),
    ("exact", "second branch Faisalabad", "r10"),
    ("variant", "who delivers orders to lahore courier", "r6"),
    ("variant", "supplier payments", "r11"),
    ("variant", "discount on bulk order", "r9"),
    ("variant", "follower count on instagram", "r12"),
    ("roman", "dukaan kahan hai Okara uniform", "r1"),
    ("roman", "budget kitna hai marketing ka", "r2"),
    ("roman", "kab call karun after 6", "r7"),
    ("paraphrase", "what do they sell", "r1"),
    ("paraphrase", "how much can they spend on ads", "r2"),
    ("paraphrase", "which day do they run short of goods", "r3"),
    ("paraphrase", "are they expanding", "r10"),
    ("paraphrase", "best time to phone them", "r7"),
    ("paraphrase", "did they turn down building software for phones", "r8"),
    ("paraphrase", "how do they settle what they owe vendors", "r11"),
    ("paraphrase", "how big is their social media audience", "r12"),
    # held out: written (2026-12-11) before the concept lexicon in memory_concepts.py was built,
    # and never used to tune it; the honest measure of paraphrase recall
    ("heldout", "what products do they offer", "r1"),
    ("heldout", "advertising spend per month", "r2"),
    ("heldout", "when do they face shortages", "r3"),
    ("heldout", "how many employees do they have", "r5"),
    ("heldout", "how long does shipping take", "r6"),
    ("heldout", "when should we ring them", "r7"),
    ("heldout", "do they want software for phones", "r8"),
    ("heldout", "buyers want cheaper prices for large quantities", "r9"),
    ("heldout", "plans for a new location", "r10"),
    ("heldout", "how are vendors paid", "r11"),
    ("heldout", "how many fans on social media", "r12"),
    ("heldout", "maal kis cheez ka bechte hain", "r1"),
]
RECALL_CLASSES = ("exact", "variant", "roman", "paraphrase", "heldout")

# --- turn intent: (expected label, message, has an earlier line) --------------------------------
INTENT_PREV = ["our white shirt stock runs out every Thursday"]
INTENT_SET: list[tuple[str, str, bool]] = [
    ("greeting", "hi", False),
    ("greeting", "Hello", False),
    ("greeting", "salam", False),
    ("greeting", "assalamualaikum", False),
    ("greeting", "hi pi", False),
    ("casual", "thanks", False),
    ("casual", "shukriya", False),
    ("casual", "how are you", False),
    ("casual", "aap kaise hain", False),
    ("casual", "ok bye", False),
    ("complaint", "I want to make a complaint", False),
    ("complaint", "this is the worst service", False),
    ("complaint", "mujhe shikayat hai", False),
    ("correction", "No, I meant the Lahore branch", False),
    ("correction", "that's wrong, we have 5 staff", False),
    ("correction", "ghalat, mera budget kam hai", False),
    ("correction", "actually it is Faisalabad", False),
    ("continuation", "and how much for that", True),
    ("continuation", "wahi wala?", True),
    ("continuation", "what about delivery", True),
    ("new_topic", "I run a bakery in Karachi and want online orders", True),
    ("new_topic", "hi, my shop stock keeps running out", False),
    ("new_topic", "mera dukaan Okara mein hai aur uniform bechta hoon", False),
    ("new_topic", "can you build a website for my clinic", False),
]
INTENT_LABELS = ("greeting", "casual", "complaint", "correction", "continuation", "new_topic")

# --- phone identity: spellings that should meet as one customer --------------------------------
PHONE_TARGET = "+923001112233"
PHONE_INTERNATIONAL = ["+92 300 1112233", "0092 300 1112233", "923001112233", "+92-300-1112233"]
PHONE_LOCAL = ["03001112233", "(0300) 111 2233"]  # known gap: no default country


def recall_order(query: str) -> list[str]:
    rows = [
        {"text": text, "source": source, "status": "owner_said", "id": rid}
        for rid, text, source in RECALL_RECORDS
    ]
    return [str(r["id"]) for r in memory_rank.order(rows, query)]


def recall_rates(cls: str) -> tuple[int, int, int]:
    """(top-1 hits, top-3 hits, cases) for one query class."""
    hits1 = hits3 = total = 0
    for kind, query, want in RECALL_CASES:
        if kind != cls:
            continue
        got = recall_order(query)
        total += 1
        hits1 += got[:1] == [want]
        hits3 += want in got[:3]
    return hits1, hits3, total


def intent_hits(label: str) -> tuple[int, int]:
    rows = [(want, text, prev) for want, text, prev in INTENT_SET if want == label]
    hits = sum(
        classify(text, INTENT_PREV if prev else None).label == want for want, text, prev in rows
    )
    return hits, len(rows)


def _meets(value: str) -> bool:
    try:
        return normalize_phone(value) == PHONE_TARGET
    except ValueError:
        return False


def run() -> dict[str, Any]:
    recall = {}
    for cls in RECALL_CLASSES:
        h1, h3, n = recall_rates(cls)
        recall[cls] = {"top1": h1, "top3": h3, "cases": n}
    intent = {}
    for label in INTENT_LABELS:
        hits, n = intent_hits(label)
        intent[label] = {"hits": hits, "cases": n}
    phone = {
        "international": {
            "hits": sum(_meets(v) for v in PHONE_INTERNATIONAL),
            "cases": len(PHONE_INTERNATIONAL),
        },
        "local": {"hits": sum(_meets(v) for v in PHONE_LOCAL), "cases": len(PHONE_LOCAL)},
    }
    return {"memory_recall": recall, "intent": intent, "phone_identity": phone}


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--json", action="store_true", help="print the numbers as JSON")
    args = parser.parse_args()
    result = run()
    if args.json:
        print(json.dumps(result, indent=2))
        return
    for group, rows in result.items():
        for name, row in rows.items():
            print(f"{group} {name}: " + ", ".join(f"{k} {v}" for k, v in row.items()))


if __name__ == "__main__":
    main()
