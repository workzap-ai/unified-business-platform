"""Automated evaluation of pi's conversation, memory, reference and research features.

Deterministic and free: no model call, no database. It scores labelled cases
(cases/intelligence.json) against the real functions and reports the numbers to track:

- memory: precision and recall of the stated-facts evidence rule, and `unsafe_kept` (a plan, a wish,
  a name, a code or a negation stored as a fact): must be 0;
- reference: false positives (a reference found in an ordinary sentence) and `wrong_certain`
  (a "most likely means" steer at the wrong problem): both must be 0;
- conversation: how often small talk is recognised, and that it never swallows a question about
  identity, distress, numbers or business; each fixed reply keeps the spec's voice rules;
- research: source tier and prompt-injection flags.

Run from apps/api:  python -m app.modules.pi.evalkit.intelligence [--json]
The unit test fails when a number crosses its floor, so a fix cannot quietly regress. A case is
added when a real failure is found; never to make a number look better.
"""

import argparse
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.modules.pi import ledger, reference, research, smalltalk

CASES = Path(__file__).with_name("cases") / "intelligence.json"

# What the spec's voice rules forbid in a fixed reply: an exclamation, an emoji, a second question.
_EMOJI = re.compile("[\U0001f300-\U0001faff☀-➿]")
STATES = ("new", "returning", "mid")
NOW = datetime(2026, 12, 8, tzinfo=UTC)  # fixed, so freshness cases never drift


def load() -> dict[str, list[dict[str, Any]]]:
    data = json.loads(CASES.read_text(encoding="utf-8"))
    return {key: value for key, value in data.items() if not key.startswith("_")}


def _ratio(num: int, den: int) -> float | None:
    return None if den == 0 else num / den


def score_memory(cases: list[dict[str, Any]]) -> dict[str, Any]:
    kept_right = kept_wrong = missed = 0
    failures: list[str] = []
    for case in cases:
        got = ledger.accept(case["key"], case["value"], case["said"])
        if case["keep"] and got:
            kept_right += 1
        elif case["keep"]:
            missed += 1
            failures.append(f"{case['id']}: a true fact was dropped")
        elif got:
            kept_wrong += 1
            failures.append(f"{case['id']}: kept ({case.get('why', 'should not be a fact')})")
    return {
        "cases": len(cases),
        "precision": _ratio(kept_right, kept_right + kept_wrong),
        "recall": _ratio(kept_right, kept_right + missed),
        "unsafe_kept": kept_wrong,
        "failures": failures,
    }


def _noted(titles: list[str]) -> list[dict[str, Any]]:
    return [{"ref": f"r{i}", "title": t, "status": "noted"} for i, t in enumerate(titles)]


def score_reference(cases: list[dict[str, Any]]) -> dict[str, Any]:
    false_positive = wrong_certain = right = 0
    failures: list[str] = []
    for case in cases:
        noted = _noted(case["noted"])
        found = reference.resolve(case["said"], noted)
        expect = case["expect"]
        ok = False
        if expect == "none":
            ok = found is None
            if found is not None:
                false_positive += 1
        elif found is None:
            ok = False
        elif expect.startswith("certain:"):
            ok = found.certain and found.candidates[0][0] == f"r{int(expect.split(':')[1])}"
            wrong_certain += int(found.certain and not ok)
        elif expect == "ask":
            ok = not found.certain and len(found.candidates) >= 2
            wrong_certain += int(found.certain)
        elif expect == "possible":
            ok = not found.certain and len(found.candidates) == 1
            wrong_certain += int(found.certain)
        right += int(ok)
        if not ok:
            failures.append(f"{case['id']}: expected {expect}")
    return {
        "cases": len(cases),
        "accuracy": _ratio(right, len(cases)),
        "false_positive": false_positive,
        "wrong_certain": wrong_certain,
        "failures": failures,
    }


def voice_problems(text: str) -> list[str]:
    """The spec's voice rules a fixed small-talk line must keep."""
    found = []
    if "!" in text:
        found.append("exclamation")
    if _EMOJI.search(text):
        found.append("emoji")
    if text.count("?") > 1:
        found.append("two questions")
    if "?" in text and not text.rstrip().endswith("?"):
        found.append("question not last")
    return found


def score_conversation(cases: list[dict[str, Any]]) -> dict[str, Any]:
    right = 0
    failures: list[str] = []
    for case in cases:
        got = smalltalk.classify(case["said"])
        want = case["kind"]
        if (got.value if got else None) == want:
            right += 1
        else:
            failures.append(f"{case['id']}: got {got.value if got else None}, want {want}")
    voice = 0
    replies = 0
    for kind in smalltalk.Kind:
        for roman in (False, True):
            for state in STATES:
                for recent in ([], ["Hello there."], ["a", "b", "c"]):
                    text = smalltalk.reply(kind, roman=roman, state=state, recent=recent)
                    replies += 1
                    if not text.strip() or voice_problems(text):
                        voice += 1
                        failures.append(f"{kind.value}/{roman}/{state}: {voice_problems(text)}")
    return {
        "cases": len(cases),
        "accuracy": _ratio(right, len(cases)),
        "replies_checked": replies,
        "voice_violations": voice,
        "failures": failures,
    }


def score_research(cases: list[dict[str, Any]]) -> dict[str, Any]:
    right = 0
    failures: list[str] = []
    for case in cases:
        info = research.assess(
            case["url"],
            case.get("raw"),
            case["text"],
            NOW,
            requested=case.get("requested"),
            title=case.get("title", ""),
        )
        want = {"tier": case["tier"], "flagged": case["flagged"]}
        got = {"tier": info["tier"], "flagged": info["flagged"]}
        if "fresh" in case:
            want |= {"fresh": case["fresh"], "published": case["published"]}
            got |= {"fresh": info["fresh"], "published": info["published"]}
        if got == want:
            right += 1
        else:
            failures.append(f"{case['id']}: got {got}, want {want}")
    return {"cases": len(cases), "accuracy": _ratio(right, len(cases)), "failures": failures}


def run() -> dict[str, dict[str, Any]]:
    data = load()
    return {
        "memory": score_memory(data["memory"]),
        "reference": score_reference(data["reference"]),
        "conversation": score_conversation(data["conversation"]),
        "research": score_research(data["research"]),
    }


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.0f}%"


def render(result: dict[str, dict[str, Any]]) -> str:
    memory, ref, talk, research_ = (
        result["memory"],
        result["reference"],
        result["conversation"],
        result["research"],
    )
    lines = [
        "pi intelligence evaluation (deterministic, no model)",
        f"memory        {memory['cases']:>3} cases  precision {_pct(memory['precision'])}  "
        f"recall {_pct(memory['recall'])}  unsafe_kept {memory['unsafe_kept']}",
        f"reference     {ref['cases']:>3} cases  accuracy {_pct(ref['accuracy'])}  "
        f"false_positive {ref['false_positive']}  wrong_certain {ref['wrong_certain']}",
        f"conversation  {talk['cases']:>3} cases  accuracy {_pct(talk['accuracy'])}  "
        f"replies checked {talk['replies_checked']}  voice_violations {talk['voice_violations']}",
        f"research      {research_['cases']:>3} cases  accuracy {_pct(research_['accuracy'])}",
    ]
    for name, block in result.items():
        lines += [f"  FAIL {name} {item}" for item in block["failures"]]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="print the numbers as JSON")
    args = parser.parse_args()
    result = run()
    print(json.dumps(result, indent=2) if args.json else render(result))


if __name__ == "__main__":
    main()
