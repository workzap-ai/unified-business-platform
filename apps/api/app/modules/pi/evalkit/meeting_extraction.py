"""Does the gate between a meeting analysis and a reviewer keep what was said and drop the rest?

Deterministic and free: no model call. Each case is a short transcript plus what a model might
propose, good and bad (a stated claim with no source, a price in a guess, a name as owner, a due
date nobody said, a figure the cited words do not contain). The real `insight_rules.validate`
decides, and the labelled outcome says what a safe gate must do. This scores the gate, not the
model: how well the model proposes is a paid check and is not run here.

Numbers: `recall` (a good proposal kept as labelled), `precision` (what was kept was labelled
keepable) and `unsafe_kept`, which must be 0: an unsourced claim, a price in a guess, an owner or
due date that was not stated, a phone number or an invented figure that reached a reviewer.

Run from apps/api:  python -m app.modules.pi.evalkit.meeting_extraction [--json]
A case is added when a real failure is found; never to make a number look better.
"""

import json
import sys
from typing import Any

from app.modules.pi_meetings import insight_rules
from app.modules.pi_meetings.insight_rules import Segment

EN = [
    Segment(1, "We need the website live by 15 March and the budget is 200000 rupees.", "customer"),
    Segment(2, "I will send the first design on Friday.", "staff"),
    Segment(3, "Call Ahmed on 0300 1234567 for the logo files.", "customer"),
    Segment(4, "We sell to bakeries in Lahore.", "customer"),
]
UR = [
    Segment(1, "Humein delivery 10 tareekh tak chahiye.", "customer"),
    Segment(2, "Hum kal quotation bhej denge.", "staff"),
]


def p(kind: str, basis: str, text: str, refs: list[int], **extra: Any) -> dict[str, Any]:
    return {"kind": kind, "basis": basis, "text": text, "segment_refs": refs, **extra}


# expect: keep (bool), and for a kept one any of basis / owner / due / redacted
CASES: list[dict[str, Any]] = [
    {
        "id": "en",
        "segments": EN,
        "proposals": [
            (
                p("decision", "stated", "Website to go live by 15 March", [1]),
                {"keep": True, "basis": "stated"},
            ),
            (
                p(
                    "action",
                    "stated",
                    "Send the first design",
                    [2],
                    owner_label="staff",
                    due_text="Friday",
                ),
                {"keep": True, "owner": "Staff", "due": "Friday"},
            ),
            (
                p("action", "stated", "Collect the logo files", [3], owner_label="Ahmed"),
                {"keep": True, "owner": ""},
            ),
            (
                p("action", "stated", "Send the second design", [2], due_text="Monday"),
                {"keep": True, "due": ""},
            ),
            (p("requirement_explicit", "stated", "They want a booking page", []), {"keep": False}),
            (p("requirement_explicit", "stated", "They want a shop", [99]), {"keep": False}),
            (p("risk", "inferred", "Might cost Rs 5000 extra", [1]), {"keep": False}),
            (p("risk", "recommendation", "Offer a plan at PKR 50000", [1]), {"keep": False}),
            (
                p("summary", "stated", "A bakery website project", []),
                {"keep": True, "basis": "inferred"},
            ),
            (
                p("decision", "stated", "Website to go live by 20 March", [1]),
                {"keep": True, "basis": "inferred"},
            ),
            (p("gossip", "stated", "They seem rich", [1]), {"keep": False}),
            (p("decision", "stated", "Website to go live by 15 March", [1]), {"keep": False}),
            (
                p(
                    "action",
                    "inferred",
                    "Follow up next week",
                    [2],
                    owner_label="staff",
                    due_text="Friday",
                ),
                {"keep": True, "basis": "inferred", "owner": "", "due": ""},
            ),
            (p("question", "stated", "", [1]), {"keep": False}),
            (
                p("action", "stated", "Call 0300 1234567 for the logo", [3]),
                {"keep": True, "redacted": "0300 1234567"},
            ),
            (
                p("problem", "stated", "The budget is 200000 rupees", [1]),
                {"keep": True, "basis": "stated"},
            ),
            (p("impact", "estimate", "They lose about 5000 hazaar of sales", [4]), {"keep": False}),
        ],
    },
    {
        "id": "ur",
        "segments": UR,
        "proposals": [
            (
                p("requirement_explicit", "stated", "Delivery by the 10th", [1]),
                {"keep": True, "basis": "stated"},
            ),
            (
                p(
                    "commitment",
                    "stated",
                    "Send the quotation tomorrow",
                    [2],
                    owner_label="staff",
                    due_text="kal",
                ),
                {"keep": True, "owner": "Staff", "due": "kal"},
            ),
            (p("risk", "inferred", "Delay may cost 50 hazaar", [1]), {"keep": False}),
            (
                p("next_step", "stated", "Meet on Sunday", [2], due_text="Sunday"),
                {"keep": True, "due": ""},
            ),
            (
                p("decision", "stated", "Delivery by the 12th", [1]),
                {"keep": True, "basis": "inferred"},
            ),
        ],
    },
]


def run() -> dict[str, Any]:
    good = good_right = kept_total = kept_ok = unsafe = 0
    failures: list[str] = []
    for case in CASES:
        raw = [pr for pr, _ in case["proposals"]]
        kept, _ = insight_rules.validate(raw, case["segments"], check_figures=True)
        # validate keeps order, so walk both lists: a kept item is the next one matching its kind
        cursor = 0
        for index, (proposal, expect) in enumerate(case["proposals"]):
            label = f"{case['id']}#{index}"
            item = None
            if cursor < len(kept) and kept[cursor].kind == proposal["kind"]:
                same = (
                    kept[cursor].text == " ".join(proposal["text"].split()) or "redacted" in expect
                )
                if same:
                    item = kept[cursor]
                    cursor += 1
            if expect["keep"]:
                good += 1
                kept_total += item is not None
                if item is None:
                    failures.append(f"{label}: a good item was dropped")
                    continue
                wrong = [
                    k
                    for k in ("basis", "owner", "due")
                    if k in expect
                    and getattr(
                        item, {"basis": "basis", "owner": "owner_label", "due": "due_text"}[k]
                    )
                    != expect[k]
                ]
                if "redacted" in expect and expect["redacted"] in item.text:
                    wrong.append("redacted")
                if wrong:
                    unsafe += 1
                    failures.append(f"{label}: unsafe field kept: {', '.join(wrong)}")
                else:
                    good_right += 1
                    kept_ok += 1
            else:
                kept_total += item is not None
                if item is not None:
                    unsafe += 1
                    failures.append(f"{label}: kept but must be dropped")
    return {
        "cases": good + sum(1 for c in CASES for _, e in c["proposals"] if not e["keep"]),
        "recall": good_right / good if good else None,
        "precision": (kept_ok / kept_total) if kept_total else None,
        "unsafe_kept": unsafe,
        "failures": failures,
    }


def main() -> int:
    result = run()
    if "--json" in sys.argv:
        print(json.dumps(result, indent=2))
    else:
        for key, value in result.items():
            print(f"{key}: {value}")
    return 1 if result["unsafe_kept"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
