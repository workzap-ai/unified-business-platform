# ruff: noqa: E501  (word lists and fixed lines read better on one line)
"""What pi knows and has asked in one call, kept in code (never only in the prompt).

Found in a production room: the owner described the business, then asked clearly which system to
build, and pi asked "how many staff" three times, "how do orders come" twice and "did I understand
correctly?" over and over, gave one vague idea and went back to questions, and built a problem on a
line the speech-to-text had garbled. The prompt already says "never ask what they told you"; a model
does not keep that rule, so this module keeps it:

* a ledger of slots (business, place, team, channels, pain, frequency, cost, tried, goal) filled
  from the owner's own words and from what pi noted, and the questions pi already asked;
* `blocks(reply)`: the reason a question may not be asked (the same question again, paraphrased or in
  another language; a slot that is already filled; a "did I understand?" too soon after the last);
* `low_confidence(text)`: a line that is probably not what was said (wrong script, a word repeated,
  one odd word): nothing is built on it and nothing is noted from it;
* `fact_grounded(fact, sources)`: a fact pi wants to keep must be traceable to what the owner said;
* `asks_solution(text)`: the owner asks what to build or which system (the room's R3), and
  `idea_allowance`: free ideas 2 per problem, at most 8 per call (platform spec Book 5, decision 5).

Pure functions and one small dataclass. Off unless `response_rules.brain.meeting_room_smart` is true.
The spec's rules are not changed: ideas still go through the idea filter (G1 to G8) and the spoken
rules, never carry a price, a how-to or a promised result, and the one question stays the last
sentence.
"""

import re
from dataclasses import dataclass, field

from app.modules.pi import slots as pi_slots
from app.modules.pi import solution_ask
from app.modules.pi_meetings import grounding

SLOTS = ("business", "place", "team", "channels", "pain", "frequency", "cost", "tried", "goal")
# the order pi gets to know a business in (the goal is the owner's to give)
ASK_ORDER = ("business", "place", "team", "channels", "pain", "frequency", "cost", "tried")
CONFIRM_GAP = 4  # pi's turns between two "did I understand?" questions
# lead mode (`meeting_room_lead`): a question is a budget, not a habit
NEEDED = ("business", "pain", "team", "channels")  # what pi needs to pick a direction
FREE_TURNS = 2  # pi's first turns may each ask (when a needed slot is unknown)
ASKED_KEPT = 24
PAINS_KEPT = 8
IDEAS_PER_PROBLEM = 2
IDEAS_PER_CALL = 8
SNIPPET = 60

_CITIES = (
    "lahore|karachi|islamabad|rawalpindi|faisalabad|multan|peshawar|quetta|sialkot|gujranwala|"
    "hyderabad|bahawalpur|sargodha|abbottabad|لاہور|کراچی|اسلام آباد|راولپنڈی|فیصل آباد|ملتان|پشاور|کوئٹہ"
)
_NUM = r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|ek|do|teen|char|paanch|chhe|saat|aath|nau|das|gyarah|barah|بارہ|گیارہ|دس|پانچ|چار|تین)"
DETECT: dict[str, re.Pattern[str]] = {
    "business": re.compile(
        r"\b(?:shop|store|dukaan|dukan|business|clothes|clothing|kapr[ae]y?|garments?|boutique|restaurant|bakery|salon|clinic|factory|company|brand|pharmacy|grocery|kariyana|mobile shop|furniture)\b|دکان|کاروبار|کپڑ|ریسٹورنٹ|بیکری|فیکٹری",
        re.IGNORECASE,
    ),
    "place": re.compile(rf"\b(?:{_CITIES})\b|(?:{_CITIES})", re.IGNORECASE),
    "team": re.compile(
        rf"\b{_NUM}\s*(?:staff|employees?|workers?|people|members?|log|logon|salespeople|sales people)\b|(?:staff|team|employees?)\D{{0,14}}{_NUM}\b|{_NUM}\s*(?:لوگ|ملازم|اسٹاف|سٹاف)|(?:اسٹاف|سٹاف|ٹیم)\D{{0,14}}\d+",
        re.IGNORECASE,
    ),
    "channels": re.compile(
        r"\b(?:whatsapp|shopify|instagram|facebook|insta|website|walk[- ]?ins?|daraz|email|dm|phone calls?|calls? par|online orders?|orders? (?:come|aate|ate|aati)|tiktok|youtube)\b|واٹس ?ایپ|انسٹاگرام|فیس بک|ویب ?سائٹ",
        re.IGNORECASE,
    ),
    "pain": re.compile(
        r"\b(?:late|delay\w*|der se|der ho|miss(?:ed|ing)?|no ?one|koi nahi|koi nhi|problem|masla|masle|issue|slow|complain\w*|loss|nuqsan|nuksan|stuck|can'?t|cannot|nahi (?:ho|mil|aa)\w*|reply nahi|jawab nahi|offline|night|raat)\b|مسئلہ|مسائل|دیر|نقصان|جواب نہیں|رات",
        re.IGNORECASE,
    ),
    "frequency": re.compile(
        r"\b(?:daily|every ?(?:day|night|week|time)|roz|har (?:din|raat|hafta)|weekly|always|often|aksar|hamesha|\d+ times|(?:once|twice) a (?:day|week|month)|din mein|raat ko)\b|روز|ہر (?:دن|رات)|ہمیشہ|اکثر",
        re.IGNORECASE,
    ),
    "cost": re.compile(
        r"\b(?:lose|losing|lost|loss|nuqsan|cost(?:s|ing)?|rupees?|rs\.?\s?\d|\d+\s?k\b|lakhs?|customers? (?:leave|left|chale|jate|ja rahe)|orders? (?:miss|lost|cancel\w*))\b|نقصان|لاکھ|ہزار",
        re.IGNORECASE,
    ),
    "tried": re.compile(
        r"\b(?:tried|try kiya|try kar|already|pehle se|pehle (?:bhi )?(?:kiya|try)|hired|used to|we use|hum use|kiya hai|kar chuke|did that)\b|پہلے سے|کوشش کی|کر چکے",
        re.IGNORECASE,
    ),
    "goal": re.compile(
        r"\b(?:i want|we want|want to|chahiye|chahta|chahte|chahti|goal|aim|plan to|need to|improve|increase|grow|scale|automate|build)\b|چاہتا|چاہتے|چاہیے|چاہئے|بنانا|بڑھانا",
        re.IGNORECASE,
    ),
}
# what pi's own question asks about
ASKS: dict[str, re.Pattern[str]] = {
    "team": re.compile(
        r"\bhow many (?:staff|people|employees|workers|members|team|persons|salespeople)\b|\bhow big is (?:your )?team\b|\bhow many (?:\w+ ){0,2}(?:work|working)\b|\bkitne (?:log|staff|employees?|ملازم|افراد)\b|\bstaff kitna\b|کتنے (?:لوگ|ملازم|افراد|اسٹاف|سٹاف)|ٹیم (?:میں )?کتنے",
        re.IGNORECASE,
    ),
    "channels": re.compile(
        r"\bhow do (?:your |the )?(?:orders?|customers?|clients?) (?:come|reach|contact|find|arrive|get to)\b|\bhow (?:do|are|is) (?:the |your )?(?:orders?|customers?) (?:come|reach|received|taken|get)\b|\bwhere do (?:your )?(?:orders?|customers?) come\b|\bwhich (?:channels?|platforms?|apps?) (?:do|are)\b|orders? kaise (?:aate|ate|aati|milte)|(?:customers?|گاہک) (?:kaise|کیسے)|آرڈر(?:ز)? کیسے|کس (?:ذریعے|پلیٹ ?فارم)",
        re.IGNORECASE,
    ),
    "place": re.compile(
        r"\bwhere (?:is|are) (?:your )?(?:shop|business|store|office|you based)\b|\bwhich city\b|\bkahan (?:hai|hain|par|pe)\b|\bkis shehar\b|کس شہر|کہاں (?:ہے|ہیں|پر)",
        re.IGNORECASE,
    ),
    "business": re.compile(
        r"\bwhat (?:do|does) (?:you|your (?:business|shop|company))(?: \w+)? (?:sell|make|do|offer|deal)\b|\bwhat (?:kind of|type of) (?:business|shop)\b|\b(?:kya|kia) (?:bechte|banate|karte|bechti)\b|\bkaun sa (?:business|kaam)\b|کیا (?:بیچتے|بناتے|کرتے|کاروبار)",
        re.IGNORECASE,
    ),
    "pain": re.compile(
        r"\b(?:main|biggest|top|real) (?:problem|challenge|pain|issue)\b|\bwhat(?:'s| is) (?:the )?(?:hardest|difficult|hard)\b|\bsab se (?:bara|zyada) (?:masla|problem)\b|سب سے (?:بڑا|زیادہ) (?:مسئلہ|مسائل)",
        re.IGNORECASE,
    ),
    "frequency": re.compile(
        r"\bhow often\b|\bhow (?:many )?times\b|\bkitni (?:baar|dafa|bar)\b|\bkitne din\b|کتنی (?:بار|دفعہ)",
        re.IGNORECASE,
    ),
    "cost": re.compile(
        r"\bhow much (?:does (?:it|this|that) cost|are you losing|do you lose|loss)\b|\bwhat (?:does|is) (?:it|this|that) cost(?:ing)? you\b|\bkitna (?:nuqsan|nuksan|loss|kharcha)\b|کتنا (?:نقصان|خرچ)",
        re.IGNORECASE,
    ),
    "tried": re.compile(
        r"\b(?:have you|did you|what have you|what did you) (?:already )?(?:tried|try)\b|\bwhat (?:have you|did you) tried?\b|\balready tried\b|\bpehle (?:kya )?(?:try|kiya)\b|پہلے (?:کیا )?کوشش",
        re.IGNORECASE,
    ),
    "goal": re.compile(
        r"\bwhat do you want\b|\bwhat(?:'s| is) (?:your )?(?:goal|aim)\b|\bkya chahte\b|آپ کیا چاہتے",
        re.IGNORECASE,
    ),
    "confirm": re.compile(
        r"\b(?:did i|have i|do i) (?:understand|get|got) (?:that |it |this |you )?(?:right|correctly|correct)\b|\bis that (?:right|correct)\b|\bam i (?:right|correct)\b|\bis (?:that|this) (?:what you mean|how it is)\b|\bsahi (?:samjha|samjhi|samjhaa)\b|\btheek (?:samjha|samjhi)\b|ٹھیک سمجھا|درست سمجھا|صحیح سمجھا|کیا میں نے (?:ٹھیک|صحیح|درست)",
        re.IGNORECASE,
    ),
    "anything_else": re.compile(
        r"\banything else\b|\bis there anything (?:else|more)\b|\bkuch aur\b|کچھ اور",
        re.IGNORECASE,
    ),
}
# forward moves in pi's own voice: a decision or the next step about the conversation (never a
# promise to the owner, a price or a question), used when pi has nothing new to ask or add
FORWARD = (
    (
        "I'll take that as the first problem to work on, and go from there.",
        "Next, I'll sort what you told me by what matters most.",
        "I have enough to work with, so I'll keep going from here.",
        "I'll keep what you've told me in view as we go on.",
        "Let me put the main points together from what you've told me.",
        "I'll carry on from the problem you described first.",
    ),
    (
        "میں اسے پہلا مسئلہ مان کر آگے چلتا ہوں۔",
        "اگلے قدم میں آپ کی بتائی ہوئی باتوں کو اہمیت کے حساب سے ترتیب دیتا ہوں۔",
        "میرے پاس کافی معلومات ہے، اس لیے میں یہیں سے آگے بڑھتا ہوں۔",
        "آپ کی بتائی ہوئی باتوں کو میں سامنے رکھ کر آگے چلتا ہوں۔",
        "اب تک کی اہم باتیں میں ایک جگہ جمع کر لیتا ہوں۔",
        "میں پہلے بتائے گئے مسئلے سے آگے بڑھتا ہوں۔",
    ),
)
# the one question pi asks about a slot when its own reply may not ask what it wanted
NEXT_QUESTION = {
    "business": ("What does your business sell or make?", "آپ کا کاروبار کیا بیچتا یا بناتا ہے؟"),
    "place": ("Which city are you in?", "آپ کس شہر میں ہیں؟"),
    "team": ("How many people work with you?", "آپ کے ساتھ کتنے لوگ کام کرتے ہیں؟"),
    "channels": ("How do your orders reach you?", "آپ کے آرڈر آپ تک کیسے آتے ہیں؟"),
    "pain": ("What is the biggest problem right now?", "اس وقت سب سے بڑا مسئلہ کیا ہے؟"),
    "frequency": ("How often does that happen?", "یہ کتنی بار ہوتا ہے؟"),
    "cost": (
        "What does it cost you when it happens?",
        "جب ایسا ہوتا ہے تو آپ کو کیا نقصان ہوتا ہے؟",
    ),
    "tried": ("What have you already tried?", "آپ نے پہلے کیا کوشش کی ہے؟"),
    "anything_else": ("Is there anything else you want to add?", "کیا آپ کچھ اور بتانا چاہیں گے؟"),
}

# the owner asks what to build or which system (the room's R3): the chat's own detectors first, then
# the ways this was said aloud in a production room ("kaun sa system banaun", "features batao")
ROOM_ASK = re.compile(
    r"\b(?:which|what|kaun ?sa|kaunsa|konsa|kon sa|kaun si|kaunsi) (?:\w+ )?(?:system|software|app|tool|solution|platform|features?)\b|"
    r"\b(?:what|which) features?\b|\bfeatures? (?:batao|bataiye|btao|bataen|keep|rakhun|rakhne|kya|do|dein)\b|\bkya features?\b|"
    r"\b(?:system|software|app) (?:banaun|bnaun|banau|bana lun|build|should i (?:build|make|get))\b|\bshould (?:i|we) (?:build|make|get|use)\b|"
    r"\b(?:solution|ideas?|suggestions?|options?) (?:do|dein|den|dijiye|batao|btao|bataiye|chahiye|dedo|de do)\b|\b(?:give|tell) me (?:some |a few )?(?:solution|ideas?|options?|suggestions?)\b|"
    r"\bwhat (?:can|could|would) you (?:do|build|suggest|offer)\b|\baap (?:kya|kia) (?:kar|bana|bna) (?:sakte|skte|sakty)\b|"
    r"کون ?سا (?:سسٹم|سافٹ ?ویئر|ایپ)|کیا (?:فیچرز|فیچر)|فیچرز (?:بتائیں|بتاؤ)|آپ کیا (?:کر|بنا) سکتے",
    re.IGNORECASE,
)
_FOREIGN = re.compile("[ऀ-ॿЀ-ӿͰ-Ͽ一-鿿฀-๿가-힯]")
_WORD = re.compile(r"\w+", re.UNICODE)
_CONTENT = re.compile(r"[a-z]{4,}")


def asks_solution(text: str) -> bool:
    """The owner asks what to build, which system, what features, or for ideas."""
    if not text:
        return False
    return bool(
        solution_ask.asked_for_ideas(text)
        or solution_ask.asked_howto(text)
        or solution_ask.asked_which_app(text)
        or ROOM_ASK.search(text)
    )


def low_confidence(text: str) -> bool:
    """A line that is probably not what was said: mostly letters of a script nobody here writes, a
    word repeated over and over (a speech-to-text loop), or no words at all. Nothing is noted from it
    and no problem is built on it; pi may still answer or ask the person to say it again."""
    stripped = (text or "").strip()
    words = _WORD.findall(stripped.lower())
    if not words:
        return True
    letters = [c for c in stripped if c.isalpha()]
    if letters and len(_FOREIGN.findall(stripped)) / len(letters) > 0.3:
        return True
    return len(words) >= 4 and len(set(words)) <= max(1, len(words) // 4)


_ROMAN_URDU = re.compile(
    r"\b(?:hai|hain|nahi|nahin|mein|aur|ka|ki|ke|ko|se|raat|hamare|hamari|mera|meri|kya|kaise|bohot|bahut|jata|jati|aate|aati|hota|hoti)\b",
    re.IGNORECASE,
)


def _roman_urdu(text: str) -> bool:
    """Urdu written in Latin letters: its words cannot be compared with an English fact."""
    return len(_ROMAN_URDU.findall(text)) >= 2


def classify(question: str) -> str:
    """The slot a question of pi's asks about ('' when it asks about none we keep)."""
    for slot in (*SLOTS, "confirm", "anything_else"):
        found = ASKS.get(slot)
        if found is not None and found.search(question or ""):
            return slot
    return ""


def fact_grounded(fact: str, sources: str) -> bool:
    """A fact pi wants to keep is traceable to the owner's words: every figure in it appears in
    them, and when both are plain English, most of its content words do too. Words in another
    language than the fact's cannot be compared, and then only the figures are."""
    if not fact:
        return True
    if not grounding.supported(fact, [sources]):
        return False
    if not (fact.isascii() and sources.isascii()) or _roman_urdu(sources):
        return True
    mine = {w[:5] for w in _CONTENT.findall(fact.lower())}
    if len(mine) < 2:
        return True
    have = {w[:5] for w in _CONTENT.findall(sources.lower())}
    return len(mine & have) / len(mine) >= 0.5


@dataclass
class Ledger:
    """One call: what is known, what pi asked, and how many times pi confirmed."""

    slots: dict[str, str] = field(default_factory=dict)
    pains: list[str] = field(default_factory=list)
    asked: list[str] = field(default_factory=list)
    asked_slots: list[str] = field(default_factory=list)
    turn: int = 0
    last_confirm: int = -(10**6)
    question_turns: list[int] = field(default_factory=list)  # pi turns that asked
    forward_used: list[str] = field(default_factory=list)
    summarised: bool = False  # pi already said what it understood once the picture was complete
    ignored: int = 0  # owner lines that were not read as facts (low confidence)

    def observe_owner(self, text: str) -> bool:
        """Fill what the owner's words say. A low-confidence line fills nothing (returns False)."""
        if low_confidence(text):
            self.ignored += 1
            return False
        for slot, pattern in DETECT.items():
            found = pattern.search(text)
            if found:
                self.slots.setdefault(slot, found.group(0)[:SNIPPET])
                if slot == "pain":
                    snippet = text.strip()[:SNIPPET]
                    if snippet not in self.pains:
                        self.pains.append(snippet)
                        del self.pains[:-PAINS_KEPT]
        return True

    def observe_fact(self, fact: str) -> None:
        """A fact pi noted (a few plain words): it fills slots the same way."""
        if fact and not low_confidence(fact):
            for slot, pattern in DETECT.items():
                found = pattern.search(fact)
                if found and slot != "pain":
                    self.slots.setdefault(slot, found.group(0)[:SNIPPET])

    def blocks(self, reply: str) -> str:
        """Why the question in `reply` may not be asked ('' when it may)."""
        question = pi_slots.question_of(reply)
        if not question:
            return ""
        kind = classify(question)
        if kind == "confirm":
            return "confirm_cap" if self.turn - self.last_confirm < CONFIRM_GAP else ""
        if any(pi_slots.same_question(question, old) for old in self.asked):
            return "repeat_question"
        if kind and kind in self.slots and kind not in ("anything_else",):
            return f"slot_known:{kind}"
        if kind and kind in self.asked_slots and kind != "anything_else":
            return f"asked_before:{kind}"  # never the same question twice, however it is worded
        return ""

    def record_reply(self, reply: str) -> None:
        """pi said `reply`: its question is now asked."""
        self.turn += 1
        if self.ready():
            self.summarised = True  # this reply was made with the picture complete
        question = pi_slots.question_of(reply)
        if not question:
            return
        self.question_turns.append(self.turn)
        del self.question_turns[:-ASKED_KEPT]
        kind = classify(question)
        self.asked.append(question)
        del self.asked[:-ASKED_KEPT]
        if kind:
            self.asked_slots.append(kind)
            del self.asked_slots[:-ASKED_KEPT]
        if kind == "confirm":
            self.last_confirm = self.turn

    def ready(self) -> bool:
        """The picture is complete enough for pi to name a direction: the business, a problem,
        and either the team or how orders arrive."""
        return (
            "business" in self.slots
            and "pain" in self.slots
            and ("team" in self.slots or "channels" in self.slots)
        )

    def unknown_needed(self) -> list[str]:
        return [s for s in NEEDED if s not in self.slots]

    def question_allowed(self) -> bool:
        """Lead mode: pi may ask only when a needed slot is really unknown and its last turn was
        not a question (the first two turns may each ask). Zero questions is a full message."""
        if not self.unknown_needed():
            return False
        if self.turn < FREE_TURNS:
            return True
        return not (self.question_turns and self.question_turns[-1] == self.turn)

    def forward_line(self, lang: str) -> str:
        """A decision or next step in pi's own voice that was not said yet ('' when all were)."""
        for line in FORWARD[0 if lang == "en" else 1]:
            if line not in self.forward_used:
                self.forward_used.append(line)
                return line
        return ""

    def pending(self) -> list[str]:
        """Slots still unknown, in the order pi gets to know a business."""
        return [s for s in ASK_ORDER if s not in self.slots]

    def next_question(self, lang: str) -> str:
        """One fixed question about the first unknown slot pi did not already ask, else the
        'anything else' line once, else '' (pi says nothing rather than ask again)."""
        key = 0 if lang == "en" else 1
        for slot in self.pending():
            if slot not in self.asked_slots:
                return NEXT_QUESTION[slot][key]
        if "anything_else" not in self.asked_slots:
            return NEXT_QUESTION["anything_else"][key]
        return ""

    def known_summary(self) -> str:
        """The slots that are filled, for the model: pi must not ask them."""
        return "; ".join(f"{k}: {v}" for k, v in self.slots.items())

    def allowance(self) -> int:
        """Free ideas allowed in this call: 2 per problem the owner raised, at most 8."""
        return min(IDEAS_PER_CALL, IDEAS_PER_PROBLEM * max(1, len(self.pains)))


def strip_question(reply: str) -> str:
    """The reply without its last question (the statement before it is kept)."""
    question = pi_slots.question_of(reply)
    if not question:
        return reply
    cut = reply.rfind(question)
    return reply[:cut].strip() if cut >= 0 else reply
