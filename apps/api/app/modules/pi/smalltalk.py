"""Small talk, briefly (platform spec 2.0.1): "Answers a greeting, a festival wish or a 'how are
you' naturally, one line, then back to them."

Before this module only a bare "hi" had a fixed reply; "how are you", "thanks", "I am tired" went to
the model and then through every business rule, which strip warmth. This is a small, conservative
path in front of the model: a message that is ONLY social (nothing else in it) gets one short line
in the person's language and one question that takes the chat back to them.

* Opt-in per workspace: `response_rules.brain.small_talk` exactly true. Off, nothing here runs.
* Conservative: the whole message must be the social phrase (plus a greeting, a "bhai", a "pi").
  Anything with business content, a number, a second question, distress or a question about pi's
  identity goes to the model exactly as before.
* The voice rules hold: at most 30 words, no exclamation mark, no emoji, no hype, no scripted
  empathy, no claim of a body or a life (R-VOICE-01/05/06/07/08, R-DISC-03). One question at most,
  and it is the last sentence (R-VOICE-02). Roman Urdu has no gendered verbs (R-GEN-01).
* A first message still says pi is an AI: the caller puts the disclosure line in front (R-DISC-01).
* A reply never opens like either of pi's last two (R-VOICE-04): the variant rotates.
* No model call for the line itself (it is only used in English or Roman Urdu, so no translation
  call either: `allowed` refuses any other reply language), no learning, no memory write, no
  problem noted. The flow only follows pi's own question through the normal listening loop;
  nothing here can loosen a rule or skip a gate.
"""

import re
from enum import StrEnum
from typing import Any


class Kind(StrEnum):
    HOW_ARE_YOU = "how_are_you"
    THANKS = "thanks"
    GOODBYE = "goodbye"
    STRAIN = "strain"  # tired, stressed, "pareshan": mild, with no business content
    GOOD_NEWS = "good_news"
    LETS_TALK = "lets_talk"


def enabled(response_rules: dict[str, Any] | None) -> bool:
    """Off unless the workspace sets brain.small_talk to exactly true."""
    brain = (response_rules or {}).get("brain")
    return isinstance(brain, dict) and brain.get("small_talk") is True


# --- detection ---------------------------------------------------------------------------------

_ADDRESS = r"(?:pi|bhai|bhaiya|yaar|yar|sir|boss|dost|bro|buddy|ji|jee|sahab|dear|please|plz)"
_GREET = (
    r"(?:hi|hello|hey|salam|salaam|aoa|assalam(?:u|o)?\s?(?:o\s)?alaikum|assalamualaikum|"
    r"good\s+(?:morning|afternoon|evening)|subah\s+bakhair)"
)
_PRE = rf"(?:(?:{_GREET}|{_ADDRESS})\s+)*"
_POST = rf"(?:\s+{_ADDRESS})*"

_CORE: dict[Kind, str] = {
    Kind.HOW_ARE_YOU: (
        r"(?:how\s+(?:are|r)\s+(?:you|u|things)(?:\s+(?:doing|today|going|my\s+friend))*|"
        r"how'?s\s+it\s+going|how\s+do\s+you\s+do|how\s+is\s+(?:your\s+day|everything)|"
        r"how\s+was\s+your\s+day|how\s+have\s+you\s+been|what'?s\s+up|whats\s+up|wassup|"
        r"hope\s+you(?:'?re|\s+are)\s+(?:well|doing\s+well|good)|"
        r"(?:(?:aap|ap|tum)\s+)?(?:kaise|kese|kaisay|kesay|kaisi|kesi)\s+(?:ho|hain|hein|hai)|"
        r"(?:aap|ap)\s+ka\s+(?:kya\s+)?ha+l(?:\s+chaal)?(?:\s+hai)?|"
        r"(?:kya|kia)\s+ha+l(?:\s+(?:hai|chaal|hain))?(?:\s+(?:aap|ap)\s+ka)?|"
        r"ha+l\s+chaal(?:\s+(?:kaisa|kesa)\s+hai)?|aaj\s+kya\s+chal\s+(?:raha|rha)\s+hai|"
        r"(?:(?:aap|ap|tum)\s+)?(?:kaisa|kesa)\s+ho|(?:aap|ap|tum)\s+(?:kaisa|kesa)\s+(?:hain|hai)|"
        r"(?:aap|ap)\s+ka\s+din\s+(?:kaisa|kesa)\s+(?:raha|guzra))"
    ),
    Kind.THANKS: (
        r"(?:(?:ok|okay|acha|achha|theek\s+hai)\s+)?"
        r"(?:(?:bohat|bahut|bohot)\s+)?(?:thank\s*(?:you|u)|thankyou|thanks|thx|ty|shukriya|shukria|"
        r"shukriah|jazak\s?allah(?:\s+khair)?|meherbani|mehrbani)"
        r"(?:\s+(?:so\s+much|a\s+lot|a\s+ton|very\s+much|bohat|bahut|again|for\s+(?:the\s+)?"
        r"(?:help|helping|reply|info|your\s+help)))*"
    ),
    Kind.GOODBYE: (
        r"(?:(?:ok|okay|chalo)\s+)?(?:bye(?:\s+bye)?|goodbye|good\s+night|"
        r"talk\s+(?:to\s+you\s+)?later|allah\s+hafiz|khuda\s+hafiz|phir\s+milte\s+hain|"
        r"phir\s+baat\s+karte\s+hain)"
    ),
    Kind.STRAIN: (
        r"(?:(?:i\s*am|i'm|im|i\s+feel|main|mein|me)\s+)?"
        r"(?:(?:so|very|really|bohat|bahut|bohot|buhat|kaafi|thora|bilkul)\s+)*"
        r"(?:tired|stressed|frustrated|worried|upset|exhausted|annoyed|pareshan|pareshaan|"
        r"preshan|thak\s+(?:gaya|gayi|gaye)|thaka(?:\s+hua)?|tension\s+mein)"
        r"(?:\s+(?:hoon|hun|hu|hon|hoo|ho\s+gaya|ho\s+gayi|hai))?"
        r"(?:\s+(?:today|aaj|ajj|kal\s+se|these\s+days))?"
    ),
    Kind.GOOD_NEWS: (
        r"(?:(?:(?:i\s*am|i'm|im|i\s+feel|main|mein)\s+)?"
        r"(?:(?:so|very|really|bohat|bahut)\s+)*(?:happy|glad|excited|khush|khus)"
        r"(?:\s+(?:today|aaj|hoon|hun|hu))*|"
        r"(?:good|great|acchi|achi|acha|achha|accha)\s+news(?:\s+(?:hai|mili|aayi|aai))?|"
        r"(?:aaj\s+)?(?:(?:mera|meri|humara|hamara)\s+)?(?:kaam|din|sale|sales|meeting|deal)\s+"
        r"(?:bohat\s+)?(?:acha|achha|accha|achi|acchi|theek|mast)\s+"
        r"(?:ho\s+gaya|ho\s+gayi|raha|rahi|guzra|guzri)|"
        r"(?:my\s+)?(?:work|day)\s+(?:went|was)\s+(?:well|good|great)(?:\s+today)?)"
    ),
    Kind.LETS_TALK: (
        r"(?:let'?s\s+(?:talk|chat)|"
        r"i\s+(?:want|need)\s+to\s+(?:talk|chat)(?:\s+(?:to|with)\s+you)?|"
        r"i\s+have\s+(?:a\s+)?(?:question|something\s+to\s+(?:ask|say|tell\s+you))|"
        r"(?:mujhe\s+)?(?:aap\s*se|ap\s*se|tum\s*se)\s+(?:ek\s+)?baat\s+karni\s+(?:hai|thi)|"
        r"(?:mujhe\s+)?ek\s+baat\s+karni\s+(?:hai|thi)|"
        r"mujhe\s+(?:ek\s+)?(?:sawal|sawaal|swal)\s+(?:poochna|puchna|pochna)\s+(?:hai|tha)|"
        r"kuch\s+(?:poochna|puchna|pochna)\s+(?:hai|tha))"
    ),
}
_PATTERNS = {
    kind: re.compile(rf"^{_PRE}{core}{_POST}$", re.IGNORECASE) for kind, core in _CORE.items()
}
_BARE_GREETING = re.compile(rf"^{_PRE}$")  # "hi", "hello pi": the fixed greeting path owns these
# Distress is never small talk (hold.DISTRESS and the safety gates own it), nor is a question about
# pi itself.
_NEVER = re.compile(
    r"can'?t\s+take|hopeless|give\s+up|end\s+it|mayoos|tang\s+aa|dil\s+toot|"
    r"are\s+you\s+(?:a\s+)?(?:human|real|person|bot|ai)|who\s+are\s+you|kaun\s+ho",
    re.IGNORECASE,
)
_MAX_WORDS = 14


def _plain(text: str) -> str:
    text = (text or "").replace("’", "'").casefold()
    text = re.sub(r"[^\w\s']", " ", text)  # punctuation and emoji
    return " ".join(text.split())


def classify(text: str) -> Kind | None:
    """What kind of small talk the message is, or None when it is anything else. The whole message
    must be the social phrase: a number, a second topic or any business word makes it None."""
    plain = _plain(text)
    if not plain or len(plain.split()) > _MAX_WORDS or any(c.isdigit() for c in plain):
        return None
    if _NEVER.search(plain) or _BARE_GREETING.match(plain):
        return None
    for kind, pattern in _PATTERNS.items():
        if pattern.match(plain):
            return kind
    return None


# --- the reply ---------------------------------------------------------------------------------

# kind -> (English lines, Roman Urdu lines). Short, plain, no "!", no emoji, no feelings claimed.
_LINES: dict[Kind, tuple[tuple[str, ...], tuple[str, ...]]] = {
    Kind.HOW_ARE_YOU: (
        (
            "All good, thanks for asking.",
            "All good here, thanks.",
            "Running fine, thanks for asking.",
        ),
        ("Main theek hoon, shukriya.", "Sab theek hai, shukriya.", "Theek hoon, aap ka shukriya."),
    ),
    Kind.THANKS: (
        ("You're welcome.", "No problem.", "Any time."),
        ("Koi baat nahi.", "Khushi se.", "Aap ka shukriya."),
    ),
    Kind.GOODBYE: (
        ("Talk soon.", "Take care, talk soon.", "Whenever you want to pick this up, I'm here."),
        (
            "Allah hafiz, phir baat hogi.",
            "Khayal rakhiye, phir baat karte hain.",
            "Phir milte hain.",
        ),
    ),
    Kind.STRAIN: (
        ("That's a lot to carry.", "That sounds like a lot.", "Sounds like a heavy stretch."),
        ("Ye kaafi bhari lag raha hai.", "Ye to bohat mushkil lag raha hai.", "Ye bojh bohat hai."),
    ),
    Kind.GOOD_NEWS: (
        ("Good to hear.", "That's good news.", "So it went well."),
        ("Ye to acchi khabar hai.", "Chalo, ye acha hua.", "Ye to behtar hua."),
    ),
    Kind.LETS_TALK: (
        ("Of course, I'm listening.", "Go ahead, I'm here.", "Yes, tell me."),
        ("Ji, boliye.", "Zaroor, aap batayein.", "Boliye, main yahin hoon."),
    ),
}
# The question that takes the chat back to them, by where the chat is (none for a goodbye).
_BACK: dict[Kind, dict[str, tuple[str, str]]] = {
    Kind.HOW_ARE_YOU: {
        "new": ("What does your business do?", "Aap ka business kya kaam karta hai?"),
        "mid": ("What's going on at the business today?", "Aaj business mein kya chal raha hai?"),
        "returning": (
            "Shall we carry on where we left off, or is something new on your mind?",
            "Jahan baat ruki thi wahin se chalein, ya koi nayi baat hai?",
        ),
    },
    Kind.THANKS: {
        "new": ("What does your business do?", "Aap ka business kya kaam karta hai?"),
        "mid": ("Anything else on your mind?", "Aur kuch poochna ya batana hai?"),
        "returning": ("Anything else on your mind?", "Aur kuch poochna ya batana hai?"),
    },
    Kind.STRAIN: {s: ("What's going on?", "Kya hua hai?") for s in ("new", "mid", "returning")},
    Kind.GOOD_NEWS: {s: ("What went well?", "Kya acha hua?") for s in ("new", "mid", "returning")},
}


def state_of(context: dict[str, Any]) -> str:
    """Where the chat is: "new" (pi has not spoken yet and nothing is known), "returning" (problems
    are already noted: resume them) or "mid" (pi has spoken in this chat)."""
    if any(h.get("role") == "ai" for h in context.get("history") or []):
        return "mid"  # pi has spoken in this chat: never "where we left off"
    return "returning" if context.get("noted_problems") else "new"


# Only the listening loop: never an offer, a document, a quote, a payment, a hold or a handoff.
LISTENING_STATES = frozenset({"S0_NEW", "S1_LISTENING", "S2_CLARIFYING", "S3_NOTED"})
# Anything pi still owes the owner comes first; these context keys are set when something is open.
OPEN_KEYS = (
    "open_requests",
    "pending_handoff",
    "open_items",
    "open_quote",
    "project_deals",
    "business_disclosure_name",
    "owner_turn_note",
    "handback_notice",
    "check_in_now",
    "team_answer_now",
    "operator_review_required",
)


def allowed(context: dict[str, Any], flow_state: str | None) -> bool:
    """May this turn be answered as small talk? Only when nothing is owed or pending: pi's last
    message did not end with a question (a "thanks" or "I am tired" in answer to "Which shop?" is an
    answer, not small talk), the flow is in the listening loop, no earlier message of a burst was
    left unanswered, nothing is open (requests, handoff, quote, deals, notices), the language is one
    whose lines are fixed here (English, Roman Urdu: the disclosure survives), and the warm-up,
    which writes its own opening, is not on for a first message."""
    if (flow_state or "S0_NEW") not in LISTENING_STATES:
        return False
    if context.get("burst_texts"):  # even an image or a voice note earlier in the burst (no text)
        return False
    if any(context.get(key) for key in OPEN_KEYS):
        return False
    if (context.get("brief") or {}).get("payment_notice_due"):
        return False
    if context.get("reply_language") not in (None, "", "en", "roman_ur"):
        return False
    spoken = [
        str(h.get("text") or "") for h in context.get("history") or [] if h.get("role") == "ai"
    ]
    if spoken and ("?" in spoken[-1][-80:] or "؟" in spoken[-1][-80:]):  # asked, even if bracketed
        return False
    return not (state_of(context) == "new" and (context.get("warmup") or {}).get("enabled"))


def _head(text: str) -> str:
    return " ".join(text.split()[:2]).casefold().strip(".,!?")


def reply(kind: Kind, *, roman: bool, state: str, recent: list[str]) -> str:
    """The line for this kind of small talk, in English or Roman Urdu: never opening like either of
    pi's last two replies (`recent`, oldest first), followed by the one question that takes the
    chat back to them (none for a goodbye or "let's talk")."""
    lines = _LINES[kind][1 if roman else 0]
    avoid = {_head(t) for t in recent[-2:]}
    start = len([t for t in recent if t]) % len(lines)
    ordered = [lines[(start + i) % len(lines)] for i in range(len(lines))]
    line = next((candidate for candidate in ordered if _head(candidate) not in avoid), ordered[0])
    back = _BACK.get(kind, {}).get(state)
    return f"{line} {back[1 if roman else 0]}" if back else line
