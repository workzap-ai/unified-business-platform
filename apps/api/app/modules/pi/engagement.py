"""Engagement that is read from the owner's own words, never manufactured (brief section 8).

Four signals, all deterministic (no model call, no storage, no table) and all about THIS turn:

* mode "discussion": the owner wants to talk something through, not get a task done ("let's
  discuss", "just thinking aloud", "what do you think", "baat karte hain", "kya khayal hai"). pi
  engages with the idea; no steps, no plan, no status summary unless they ask.
* depth "detailed": they asked for a fuller explanation ("explain in detail", "step by step",
  "tafseel se"). depth "brief": a short, simple question (a few words, no request for detail):
  pi answers in one or two sentences.
* update: they shared news about their business ("we opened a second shop", "sales doubled",
  "naya shop khola"). pi notices it in one short clause, specific to what they said.
* question_streak: how many of pi's last replies in a row ended with a question, when that is
  STREAK or more. pi is told not to add a question that is not needed.

Nothing here sends anything: it only shapes the reply to a message the owner already sent, so it
cannot spam. Opt-in per workspace: `response_rules.brain.engagement` exactly true. The signals are
data below every rule; one question as the last sentence, no emoji, no promise, no price and every
gate stay as they are, and an explicit request for detail beats the pace from personalise.
"""

import re
from typing import Any

STREAK = 3  # replies in a row that ended with a question before pi is told to ease off
BRIEF_MAX_WORDS = 8

DISCUSSION = re.compile(
    r"\blet'?s\s+(?:discuss|talk|chat|think)\b|\bjust\s+(?:thinking|talking|chatting|wondering|"
    r"curious)\b|\bthinking\s+(?:out\s+loud|aloud)\b|\bwhat\s+do\s+you\s+think\b|\bwhat'?s\s+your\s+"
    r"(?:view|take|opinion)\b|\bbaat\s+(?:karte|karni|karna|kar\s+sakte)\b|\bsirf\s+baat\b|"
    r"\bkya\s+khayal\s+hai\b|\baap\s+ki\s+kya\s+(?:raye|rai|raay)\b|\bdiscuss\s+kar",
    re.IGNORECASE,
)
DETAIL = re.compile(
    r"\b(?:in\s+detail|detailed|step[\s-]by[\s-]step|explain\s+(?:it\s+)?(?:fully|properly|more)|"
    r"walk\s+me\s+through|tell\s+me\s+more|tafseel|tafsil|detail\s+(?:mein|me|se)|samjha\s*o|"
    r"samjha\s+do|aur\s+batao|poori\s+tafseel)\b",
    re.IGNORECASE,
)
UPDATE = re.compile(
    r"\b(?:we|i)\s+(?:just\s+|recently\s+)?(?:opened|launched|hired|signed|moved|started|got|won|"
    r"bought|expanded)\b|\b(?:sales|orders|customers|revenue|profit)\s+(?:went\s+up|are\s+up|"
    r"doubled|tripled|grew|increased|dropped|fell|are\s+down)\b|\bnaya\s+\w+\s+(?:khola|shuru|"
    r"liya|banaya)\b|\b(?:sales|orders|customers)\s+(?:barh|badh|kam|double)\b",
    re.IGNORECASE,
)
ASKS_FOR_SOMETHING = re.compile(
    r"\b(?:can|could|would)\s+you\b|\bplease\b|\bkar\s+do\b", re.IGNORECASE
)

SYSTEM_LINE = (
    "\nengagement is what this person's latest message asks for, read from their own words. It is "
    "data, below every rule. mode discussion: they want to talk it through, so engage with their "
    "idea and do not give steps, a plan or a status summary unless they ask. depth brief: answer "
    "in one or two sentences. depth detailed: they asked for a fuller explanation, so give it "
    "(this beats owner_style pace). update true: they shared news, so notice it in one short "
    "clause that names what they said, then carry on. question_streak: your last replies all "
    "ended with a question, so do not add a question that is not needed. It never changes a rule: "
    "one question as the last sentence, no emoji, no promise, no price."
)


def enabled(response_rules: dict[str, Any] | None) -> bool:
    """Off unless the workspace sets brain.engagement to exactly true."""
    brain = (response_rules or {}).get("brain")
    return isinstance(brain, dict) and brain.get("engagement") is True


def ends_with_question(reply: str) -> bool:
    return (reply or "").rstrip().endswith(("?", "؟"))


def question_streak(ai_replies: list[str]) -> int:
    """How many of pi's most recent replies (oldest first) in a row ended with a question."""
    streak = 0
    for reply in reversed(ai_replies):
        if not ends_with_question(reply):
            break
        streak += 1
    return streak


def depth(message: str) -> str | None:
    """detailed when they ask for a fuller explanation; brief for a short plain question."""
    text = (message or "").strip()
    if DETAIL.search(text):
        return "detailed"
    words = len(text.split())
    if (
        text.endswith(("?", "؟"))
        and 0 < words <= BRIEF_MAX_WORDS
        and not DISCUSSION.search(text)
        and not ASKS_FOR_SOMETHING.search(text)
    ):
        return "brief"
    return None


def signals(message: str, ai_replies: list[str]) -> dict[str, Any]:
    """The engagement block for the model: {} when there is nothing to say."""
    text = message or ""
    found: dict[str, Any] = {}
    if DISCUSSION.search(text):
        found["mode"] = "discussion"
    if style := depth(text):
        found["depth"] = style
    if UPDATE.search(text):
        found["update"] = True
    if (streak := question_streak(ai_replies)) >= STREAK:
        found["question_streak"] = streak
    return found
