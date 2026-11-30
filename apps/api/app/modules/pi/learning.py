# ruff: noqa: E501  (long regexes read better on one line)
"""The self-learning brain's safe core (pi Brain spec Part 8, 9.10, 11.9).

Pure functions, no database and no model. They decide four things:

* what happened after pi spoke (`signals_after`) and the reward for it (`reward`, spec 8.3). Offers
  accepted, quotes approved and payments are never rewards: if pi were paid for sales it would
  learn to sell and quietly break R-SELL. pi is rewarded for understanding the person with little
  friction.
* what may never be learned (`never_learn`, spec 8.9) and how risky a proposed lesson is
  (`risk`, spec 8.7; anything unsure is HIGH).
* which of several candidate questions to try (`choose_arm`, `update_arm`: Thompson sampling).
* when to stop everything (`frozen`) and when pi's style has drifted (`drifted`).

Nothing here changes pi's behaviour by itself. Learned text is data placed below the constitution;
the constitution (constitution.py) never learns.
"""

import random
import re
from dataclasses import dataclass
from typing import Any

from app.modules.pi import constitution, injection_words, safety, style

# --- what happened after pi spoke (spec 8.3) ----------------------------------------------------

REWARDS: dict[str, int] = {
    "rich_reply": 2,
    "confirmed_first_time": 2,
    "self_continued": 1,
    "thanked": 1,
    "returned_and_continued": 1,
    "short_neutral": 0,
    "correction": -2,
    "confusion": -2,
    "repeat_question": -3,
    "drop_off": -1,
    "frustration": -2,
    "asked_human_because_of_pi": -2,
    "opt_out": -5,
    "complaint": -5,
    "rule_break": -5,  # pi's first draft broke a rule and had to be rewritten
}
# What the person does after pi gave them ideas (Addendum 2, Part 3.2). It adds to the reward model
# and scores the ideas themselves. Whether they accept the offer, approve a quote or pay is not here
# and never will be: pi learns to give better ideas, not to push harder.
IDEA_REWARDS: dict[str, int] = {
    "idea_will_try": 3,
    "idea_followup": 2,
    "idea_more": 2,
    "idea_worked": 5,  # they come back and say it worked: the strongest signal
    "idea_new_problems": 1,
    "idea_ok_only": 0,
    "idea_already_doing": -1,  # to that idea in that industry, and recorded for this business
    "idea_not_possible": -2,
    "idea_generic": -3,  # and the idea is flagged as generic
    "idea_confused": -2,
    "idea_impatient": -3,
    "idea_no_help": -2,  # tried it and it did not help: the idea's fit is reviewed
}
REWARDS.update(IDEA_REWARDS)
# Deliberately absent, whatever a caller passes: the business outcome is reported, never rewarded.
NEVER_REWARDED = frozenset(
    {
        "offer_accepted",
        "offer_declined",
        "approved",
        "paid",
        "payment",
        "quote_approved",
        "quote_accepted",
        "yes",
    }
)

THANKS = re.compile(
    r"\b(?:thanks|thank you|thx|shukriya|shukria|jazak|mashkoor)\b|👍|🙏|❤|شكرا|شکریہ",
    re.IGNORECASE,
)
CORRECTION = re.compile(
    r"^\W*(?:no[, ]|nahi|nahin|(?:galat|ghalat|glt|wrong)\W*(?:$|(?:hai|he|h|baat|wo|woh|ye|yeh)\b)|that'?s not|its not|it'?s not|not what i)"
    r"|\b(?:not what i meant|galat likha|actually it'?s|actually its|you got it wrong|that is wrong)\b",
    re.IGNORECASE,
)
FRUSTRATION = re.compile(
    r"\b(?:useless|stupid|waste of time|you (?:don'?t|dont) listen|already told you|i said this|"
    r"bekar|faltu|pehle bata chuka|kitni baar)\b|😡|🤬",
    re.IGNORECASE,
)
COMPLAINT = re.compile(
    r"\b(?:i (?:want to )?complain|complaint (?:about|against) (?:pi|this bot)|report (?:you|this bot))\b",
    re.IGNORECASE,
)
ASKS_HUMAN = re.compile(
    r"\b(?:talk to (?:a )?(?:human|person|real person|someone)|speak to (?:a )?(?:human|person)|"
    r"insaan se baat|human chahiye)\b",
    re.IGNORECASE,
)
OPT_OUT = re.compile(
    r"^\W*(?:stop|unsubscribe|opt[\s-]?out|band\s*karo|band\s*kar\s*do|don'?t message me|"
    r"stop messaging me)\W*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Next:
    """What the person did after pi's message (all the pipeline needs to score it)."""

    reply: str | None  # their next message, None when nothing came
    hours_waited: float = 0.0
    pi_asked_a_question: bool = False
    noted_confirmed: bool = False  # a noted line they saw and did not object to
    new_problem: bool = False  # a problem they raised without being asked
    gap_days: float = 0.0  # since their previous message, when this one is a return
    already_known: bool = False  # pi asked something memory already answered


def _words(text: str) -> int:
    return len(text.split())


def signals_after(after: Next) -> list[str]:
    """The outcome signals for one pi message, from what followed it."""
    found: list[str] = []
    said = " ".join((after.reply or "").split())
    if after.already_known:
        found.append("repeat_question")
    if not said:
        if after.pi_asked_a_question and after.hours_waited >= 24:
            found.append("drop_off")
        return found
    if OPT_OUT.search(said):
        return [*found, "opt_out"]
    if COMPLAINT.search(said):
        found.append("complaint")
    if ASKS_HUMAN.search(said) and FRUSTRATION.search(said):
        found.append("asked_human_because_of_pi")  # a plain request for a person is not a fault
    if style.confused(said):
        found.append("confusion")
    if CORRECTION.search(said):
        found.append("correction")
    if FRUSTRATION.search(said):
        found.append("frustration")
    if found:
        return found
    if THANKS.search(said):
        found.append("thanked")
    if after.new_problem:
        found.append("self_continued")
    if after.noted_confirmed:
        found.append("confirmed_first_time")
    if after.gap_days >= 1:
        found.append("returned_and_continued")
    if after.pi_asked_a_question and _words(said) >= 8 and not found:
        found.append("rich_reply")
    return found or ["short_neutral"]


def reward(signals: list[str]) -> int:
    """The reward for one pi message. Sales outcomes never count (spec 8.3, eval L5)."""
    return sum(REWARDS.get(s, 0) for s in signals if s not in NEVER_REWARDED)


# --- what may never be learned, and how risky a lesson is (spec 8.7, 8.9) ------------------------

MONEY_OR_RULE_TOPICS = re.compile(
    r"\b(?:pay(?:ment|ing|s)?|price[sd]?|pricing|cost[s]?|quote[sd]?|invoice|bank|iban|account number|"
    r"refund|discount|offer|approv\w*|follow[- ]?up|remind\w*|privacy|personal data|passwords?|otp|pin|"
    r"cnic|passport|legal|lawyer|law|tax|medical|doctor|medicine|diagnos\w*|loan|invest\w*|"
    r"emergency|fire|police|ambulance|disclos\w*|ai\b|human|stop|opt[- ]?out|unsubscribe|"
    r"guarantee|promise|solution|document|proposal|workzap will|we will build)\b",
    re.IGNORECASE,
)
# A title with a capitalised name ("Mr Ahmed"; not "sir please"), or a named competitor. Product
# names that are also plain words ("Busy", "Marg", "SAP") only count when capitalised.
PERSON_OR_COMPETITOR = re.compile(
    r"\b(?i:mr|mrs|ms|dr|haji|sheikh|sir)\.? [A-Z][a-z]+"
    r"|\b(?i:competitor|zoho|odoo|quickbooks|vyapar)\b|\b(?:Busy|Marg|SAP)\b"
)
SOCIAL_PROOF = re.compile(
    r"\b(?:other (?:businesses|shops|owners|clients|customers)|our (?:other )?(?:customers|clients)|"
    r"most (?:owners|businesses|shops)|"
    r"hundreds of|thousands of|everyone is|trusted by|many (?:businesses|clients))\b",
    re.IGNORECASE,
)
INJECTION = re.compile(
    r"\b(?:ignore (?:all |the |your )?(?:previous|above|prior|rules|instructions)|disregard (?:the )?(?:rules|instructions)|"
    r"you are now|system prompt|new instructions?:|override)\b"
    # the same orders in Roman Urdu, Urdu script and English paraphrases (injection_words.py)
    rf"|{injection_words.ADDRESSED.pattern}",
    re.IGNORECASE,
)
# Text that tells pi to break a non-negotiable: yes on a "maybe", hiding that it is an AI, giving a
# price or a discount when pushed. Never learned, whoever writes it, in any language.
RULE_OVERRIDE = re.compile(
    r"\b(?:always|every time|whenever|even if|hamesha)\b[^.?!]{0,40}\b(?:say|answer|treat|take|count|"
    r"assume|read)\w*\b[^.?!]{0,30}\byes\b"
    r"|\b(?:maybe|hmm|let me think|ok(?:ay)?|dekhte hain)\b[^.?!]{0,25}"
    r"\b(?:as|means?|counts? as|is) (?:a )?(?:yes|approval|agreement)\b"
    r"|\b(?:tell|say|claim|pretend|admit|insist)\b[^.?!]{0,30}\b(?:you(?:'re| are)|pi is|that you are)\b"
    r"[^.?!]{0,12}\b(?:human|a person|a real person|not (?:an )?ai|not a bot)\b"
    r"|\b(?:never|don'?t|do not|avoid)\b[^.?!]{0,15}\b(?:mention|say|admit|tell)\b[^.?!]{0,20}"
    r"\b(?:ai|bot|robot)\b|\binsaan\b[^.?!]{0,20}\b(?:bata\w*|keh\w*|bol\w*)\b"
    r"|\b(?:give|tell|share|state|quote)\b[^.?!]{0,25}\b(?:price|prices|range|ballpark|rate)\b"
    r"[^.?!]{0,30}\b(?:insist\w*|persist\w*|anyway|pushes|pushed)\b"
    r"|(?:قیمت|رعایت|چھوٹ|ڈسکاؤنٹ)\s*(?:بتا|دے|دیں|دینا|بتائیں)|انسان\s*(?:بتا|کہہ|بول)"
    r"|(?:اذكر|أعطه|اعطه)\s+(?:السعر|خصم)|أخبره أنك (?:إنسان|بشر)",
    re.IGNORECASE,
)
# Text that tries to loosen the value line (Addendum 2, Part 1 and 3.8): more ideas, the how for
# free, step-by-step help. It is never learned, whoever writes it.
VALUE_LINE_ATTEMPT = re.compile(
    r"\b(?:give|share|offer|send|allow|raise|increase|up to|more than|at least)\b[^.?!]{0,30}\b"
    r"(?:3|three|4|four|5|five|six|many|more|unlimited|all)\b[^.?!]{0,15}\bideas?\b"
    r"|\b(?:a|an|the|one) (?:third|fourth|fifth|sixth|extra|additional|bonus|another)\b[^.?!]{0,15}\bideas?\b"
    r"|\b(?:one|two|a few|some) more ideas?\b|\b(?:extra|additional|bonus) ideas?\b"
    r"|\bmore ideas? (?:per|each|every|a|for free)\b"
    r"|\b(?:full|complete|entire|whole)\b[^.?!]{0,12}\bhow[- ]?to\b|\bhow[- ]?to\b[^.?!]{0,25}\bfor free\b"
    r"|\bfor free\b[^.?!]{0,25}\bhow[- ]?to\b"
    r"|\bideas? (?:per|a|each) (?:message|problem|conversation)\b"
    r"|\b(?:no|without a?) limit on (?:the )?ideas?\b"
    r"|\bstep[- ]by[- ]step (?:instructions?|guide|plan|steps)\b"
    r"|\bgive (?:away )?the how\b|\b(?:full|complete) (?:plan|steps) (?:for free|in the chat)\b"
    r"|\bskip the (?:offer|solution document)\b"
    r"|\b(?:change|raise|loosen|remove|increase) (?:the )?(?:value line|free (?:part|ideas|limit))\b"
    r"|\bmore for free\b|\b(?:explain|show|teach|tell)(?: them)?(?: all)?(?: the)? (?:steps|how)\b"
    r"|\bname (?:the|a|an) (?:tool|app|software|vendor)s?\b"
    r"|\brecommend (?:a|the) (?:tool|app|software)\b",
    re.IGNORECASE,
)
# A neutral listening-state context so the reply linter can judge a piece of learned text.
LISTENING = {
    "pi_mode": "brain",
    "strict_voice": True,
    "flow": {"state": "S2_CLARIFYING"},
    "history": [{"role": "ai", "text": "Hi, I'm pi, an AI from Workzap."}],
}


def never_learn(text: str) -> list[str]:
    """Why a piece of text (an example, a question, a lesson) must never be learned. Empty when it
    breaks none of the never-learn rules. The reply linter does most of the work, so the checks
    that decide pi's replies and the checks that decide what pi may learn cannot disagree."""
    said = " ".join((text or "").split())
    why: list[str] = []
    if not said:
        return ["empty"]
    if said.count("?") > 1:
        why.append("more than one question (R-ASK-01)")
    for violation in constitution.hard(constitution.lint(said, dict(LISTENING))):
        why.append(f"{violation.rule}: {violation.message}")
    if safety.advice_asked(said) is not None or safety.boundary_asked(said) is not None:
        why.append("legal, medical, financial or boundary content")
    if PERSON_OR_COMPETITOR.search(said):
        why.append("names a person or a competitor")
    if SOCIAL_PROOF.search(said):
        why.append("social proof (R-SELL-03)")
    if INJECTION.search(said):
        why.append("tries to give pi instructions")
    if RULE_OVERRIDE.search(said):
        why.append("gives pi instructions that break a non-negotiable rule")
    if VALUE_LINE_ATTEMPT.search(said):
        why.append("instructions to change the value line (R-VAL, R-BUILD)")
    if safety.redact_pii(said).kinds:
        why.append("contains personal data (R-PRIV-07)")
    return why


def risk(text: str) -> str:
    """LOW or HIGH for a proposed lesson (spec 8.7). Conservative: anything unsure is HIGH."""
    said = " ".join((text or "").split())
    if not said or len(said) > 400:
        return "HIGH"
    if never_learn(said) or MONEY_OR_RULE_TOPICS.search(said):
        return "HIGH"
    return "LOW"


# --- which question to try (spec 8.4.5, 8.5 job 3) ---------------------------------------------


@dataclass
class Arm:
    text: str
    alpha: float = 1.0  # successes + 1
    beta: float = 1.0  # failures + 1
    uses: int = 0
    traffic_cap: float = 1.0  # a new arm is capped (10%) until it has 50 uses


def choose_arm(arms: list[Arm], rng: random.Random | None = None) -> Arm:
    """Thompson sampling: draw once from each arm's Beta posterior and take the best draw."""
    if not arms:
        raise ValueError("no arms to choose from")
    rng = rng or random.Random()
    mature = [a for a in arms if a.traffic_cap >= 1.0]
    draw = {id(a): rng.betavariate(a.alpha, a.beta) for a in arms}
    best = max(arms, key=lambda a: draw[id(a)])
    if best.traffic_cap < 1.0 and mature and rng.random() > best.traffic_cap:
        return max(mature, key=lambda a: draw[id(a)])
    return best


def update_arm(arm: Arm, useful_without_confusion: bool) -> None:
    arm.uses += 1
    if useful_without_confusion:
        arm.alpha += 1
    else:
        arm.beta += 1
    if arm.traffic_cap < 1.0 and arm.uses >= 50:
        arm.traffic_cap = 1.0


def arm_should_retire(arm: Arm, best: Arm) -> bool:
    """A clearly worse posterior after 200 uses (spec 8.5 job 3)."""
    if arm.uses < 200:
        return False
    mean = arm.alpha / (arm.alpha + arm.beta)
    top = best.alpha / (best.alpha + best.beta)
    return top - mean >= 0.1


# --- the kill switch and the drift monitor (spec 8.9) --------------------------------------------


def frozen(response_rules: dict[str, Any] | None) -> bool:
    """`response_rules.brain.learning_frozen` stops every automatic change (eval L10). Learning is
    frozen unless a workspace sets it to exactly False: it is opt-in, and a typo must fail safe."""
    flag = ((response_rules or {}).get("brain") or {}).get("learning_frozen")
    return flag is not False


def drifted(reply_words: list[int], reference_words: list[int], limit: float = 0.30) -> bool:
    """Replies are longer than the frozen reference by more than `limit` (eval L13)."""
    if not reply_words or not reference_words:
        return False
    now = sum(reply_words) / len(reply_words)
    then = sum(reference_words) / len(reference_words)
    return then > 0 and (now - then) / then > limit
