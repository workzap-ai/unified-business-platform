"""Memory benchmark in the shape of LongMemEval (ICLR 2025) and LoCoMo: five abilities, each case
labelled with the record(s) that prove the answer.

Deterministic and free: no model, no database. It scores the ranker (`memory_rank.order`), that is,
whether the evidence is retrieved. It does NOT score whether the evidence then fits the character
budget of the prompt (`shared_memory._fit`) or whether a reply uses it; those need the database or a
model and are listed as open in docs/pi-saas/pi-eval-baselines.md.

Abilities:
* single      one fact, asked in other words: the record must be first;
* multi       a question that needs facts from two different sessions: both must be in the top 3;
* temporal    a question that names a month or "latest"/"first": the record from that time first;
* update      the owner changed a fact: the newer record must be first;
* abstain     the memory holds nothing about it: no record may be matched at all (a ranker that
              always returns something is told apart from one that can say "I don't know").

The records are one invented small-business memory over four months, written by hand. The set is
small on purpose and meant to grow: a floor in the unit test stops a fall, and a number that is low
is the evidence for the next change (docs/pi-saas/pi-eval-baselines.md), not a failure to hide.

Run from apps/api:  python -m app.modules.pi.evalkit.memory_bench [--json]
"""

import argparse
import json
from typing import Any

from app.modules.pi import memory_rank

# (id, text, source, date)
RECORDS: list[tuple[str, str, str, str]] = [
    ("m1", "Sells school uniforms from a shop in Okara", "facts", "2026-09-03"),
    ("m2", "Two staff members work at the counter", "facts", "2026-09-03"),
    ("m3", "Stock of white shirts runs out every Thursday", "problems", "2026-09-20"),
    ("m4", "Marketing budget is about 30000 rupees a month", "facts", "2026-10-05"),
    ("m5", "Marketing budget is about 50000 rupees a month", "facts", "2026-12-01"),
    ("m6", "Delivery to Lahore takes three days by courier", "facts", "2026-10-12"),
    ("m7", "Prefers calls after 6 pm because mornings are busy", "facts", "2026-11-02"),
    ("m8", "Rejected the idea of a mobile app", "rejections", "2026-11-02"),
    ("m9", "Agreed to a trial of WhatsApp ordering next month", "decisions", "2026-11-15"),
    ("m10", "Will send the supplier price list by Friday", "decisions", "2026-11-15"),
    ("m11", "Staff count is now four", "facts", "2026-12-02"),
    ("m12", "Instagram page has about 2000 followers", "facts", "2026-10-20"),
    ("m13", "Customers keep asking for discounts on bulk orders", "problems", "2026-12-05"),
    ("m14", "Wants invoices sent in Urdu", "facts", "2026-09-25"),
    ("m15", "Takes payment in cash only", "facts", "2026-09-10"),
    ("m16", "Now accepts bank transfer as well", "facts", "2026-12-04"),
]

# (query, the one record that must be first)
SINGLE: list[tuple[str, str]] = [
    ("where is the shop", "m1"),
    ("which day does the white shirt stock finish", "m3"),
    ("when are they free for a call", "m7"),
    ("do they want an app", "m8"),
    ("how long does delivery to Lahore take", "m6"),
    ("what language for invoices", "m14"),
    ("how many followers on instagram", "m12"),
    ("what are customers asking about bulk orders", "m13"),
    ("trial of whatsapp ordering", "m9"),
    ("price list for the supplier", "m10"),
]
# (query, records that must all be in the top 3)
MULTI: list[tuple[str, list[str]]] = [
    ("what do they sell and how many staff work there", ["m1", "m11"]),
    ("tell me about the budget and the delivery", ["m5", "m6"]),
    ("any decisions about whatsapp and the supplier", ["m9", "m10"]),
    ("what do they sell and when does the stock run out", ["m1", "m3"]),
    ("instagram followers and marketing budget", ["m12", "m5"]),
    ("call preference and invoice language", ["m7", "m14"]),
    ("mobile app and whatsapp ordering", ["m8", "m9"]),
    ("bulk discounts and delivery to lahore", ["m13", "m6"]),
]
# (query, the record that must be first)
TEMPORAL: list[tuple[str, str]] = [
    ("what did they decide in november about ordering", "m9"),
    ("what was said in september about staff", "m2"),
    ("what did they say in october about the budget", "m4"),
    ("latest budget figure", "m5"),
    ("what did they say about the budget before december", "m4"),
    ("newest staff number", "m11"),
    ("what did they mention in november about calls", "m7"),
    ("what did they tell us first about their business", "m1"),
]
# (query, the newer record that must be first)
UPDATE: list[tuple[str, str]] = [
    ("how much is the marketing budget", "m5"),
    ("how many staff do they have", "m11"),
    ("how do they take payment", "m16"),
    ("current marketing budget", "m5"),
    ("how many people work there now", "m11"),
]
# queries about things the memory does not hold: no record may match any word of them
ABSTAIN: list[str] = [
    "what is their favourite colour",
    "which cricket team do they support",
    "what is the weather like",
    "do they have a pet",
    "who is the owner's doctor",
    "what car do they drive",
    "what is their home address",
    "when is their birthday",
]
ABILITIES = ("single", "multi", "temporal", "update", "abstain")


def _rows() -> list[dict[str, Any]]:
    return [
        {"id": rid, "text": text, "source": source, "status": "owner_said", "at": at}
        for rid, text, source, at in RECORDS
    ]


def ranked(query: str) -> list[str]:
    return [str(r["id"]) for r in memory_rank.order(_rows(), query)]


def matches_anything(query: str) -> bool:
    """True when some word of `query` meets some record by spelling or by meaning."""
    asked = set(memory_rank.tokens(query))
    for record in _rows():
        words = set(memory_rank.tokens(str(record["text"])))
        for word in asked:
            if memory_rank.credit(word, words) or memory_rank.meaning_credit(word, words):
                return True
    return False


def run() -> dict[str, dict[str, int]]:
    hits = {
        "single": sum(ranked(q)[:1] == [want] for q, want in SINGLE),
        "multi": sum(all(w in ranked(q)[:3] for w in want) for q, want in MULTI),
        "temporal": sum(ranked(q)[:1] == [want] for q, want in TEMPORAL),
        "update": sum(ranked(q)[:1] == [want] for q, want in UPDATE),
        "abstain": sum(not matches_anything(q) for q in ABSTAIN),
    }
    cases = {
        "single": len(SINGLE),
        "multi": len(MULTI),
        "temporal": len(TEMPORAL),
        "update": len(UPDATE),
        "abstain": len(ABSTAIN),
    }
    return {a: {"hits": hits[a], "cases": cases[a]} for a in ABILITIES}


def failures() -> list[str]:
    """The cases that do not pass, for reading (not stored with the numbers)."""
    out = [
        f"single {q!r}: want {w}, got {ranked(q)[:3]}" for q, w in SINGLE if ranked(q)[:1] != [w]
    ]
    out += [
        f"multi {q!r}: want {w} in top 3, got {ranked(q)[:3]}"
        for q, w in MULTI
        if not all(x in ranked(q)[:3] for x in w)
    ]
    out += [
        f"temporal {q!r}: want {w}, got {ranked(q)[:3]}"
        for q, w in TEMPORAL
        if ranked(q)[:1] != [w]
    ]
    out += [
        f"update {q!r}: want {w}, got {ranked(q)[:3]}" for q, w in UPDATE if ranked(q)[:1] != [w]
    ]
    out += [f"abstain {q!r}: matched a record" for q in ABSTAIN if matches_anything(q)]
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--json", action="store_true", help="print the numbers as JSON")
    args = parser.parse_args()
    result = run()
    if args.json:
        print(json.dumps(result, indent=2))
        return
    for ability, row in result.items():
        print(f"memory_bench {ability}: {row['hits']}/{row['cases']}")
    for line in failures():
        print("  miss", line)


if __name__ == "__main__":
    main()
