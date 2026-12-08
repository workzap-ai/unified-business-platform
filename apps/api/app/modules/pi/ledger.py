"""B6 S6: the stated-facts ledger (design: docs/pi-saas/pi-s6-stated-facts-design.md).

Facts the owner stated that are not one of the 10 profile keys (how many shops, stock value, the
tool they use today) are kept as `pi_memories` rows, kind "context", key `fact_<name>`. No new
table. The rules, all in code:

* Opt-in per workspace: `response_rules.brain.stated_facts` exactly true. Off, nothing here runs.
* Only a key in `LEDGER_KEYS` is kept; the model cannot invent a key.
* The evidence rule: a value is kept only if the owner's own message holds it (every number and
  every long word of the value is in what they wrote). The model cannot write a fact they did
  not say.
* The value passes the same redactor as every memory fact (card, ID, contact, health: refused).
* A correction archives the old row (R-MEM-04); a fact not restated for 90 days is no longer read.
* The ledger is data below the rules. It never loosens a gate and it is never learned from.
* `memory_block.forget` (erase_customer) removes ledger rows with every other memory row.
"""

import json
import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.pi import latency, memory_block, safety
from app.modules.pi.models import PiMemory
from app.modules.pi.reply_gates import _questions
from app.shared.scope import WorkspaceScope

logger = logging.getLogger(__name__)

EXPIRY_DAYS = 90
BLOCK_CHARS = 400  # the ledger block as JSON; apart from the 700-character what_i_know block
ROW_PREFIX = "fact_"
MAX_PER_TURN = 6

# key: (longest value, what it is). The description is what the extractor is told.
LEDGER_KEYS: dict[str, tuple[int, str]] = {
    "shops": (40, "how many shops or branches they run"),
    "stock_value": (40, "what their stock is worth, with the number"),
    "staff_count": (40, "how many people work for them"),
    "opening_hours": (60, "when they open and close"),
    "supply_source": (60, "where stock comes from, as a type (wholesaler, factory), never a name"),
    "pos_tool": (60, "the till, POS or billing tool they use"),
    "accounting_tool": (60, "how they keep accounts (a tool, a ledger book, an accountant role)"),
    "monthly_sales": (40, "their sales per month, with the number"),
    "payment_methods": (60, "how customers pay them (cash, bank transfer, card, wallet)"),
    "delivery": (60, "how they deliver, if they do"),
    "busiest_time": (60, "when they are busiest"),
    "main_product": (60, "what they mostly sell"),
}


def enabled(response_rules: dict[str, Any] | None) -> bool:
    """Off unless the workspace sets brain.stated_facts to exactly true."""
    brain = (response_rules or {}).get("brain")
    return isinstance(brain, dict) and brain.get("stated_facts") is True


def row_key(key: str) -> str:
    return f"{ROW_PREFIX}{key}"


def key_of_row(row: str) -> str | None:
    """The ledger key of a stored row key, or None for anything else (profile keys, unknown)."""
    if row.startswith(ROW_PREFIX) and (key := row[len(ROW_PREFIX) :]) in LEDGER_KEYS:
        return key
    return None


_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_WORD = re.compile(r"[^\W\d_]{3,}")
_TOKEN = re.compile(r"\d+(?:\.\d+)?|[^\W\d_]+")

# For a count or an amount the number must sit next to the noun that key is about: "5 staff" is
# never "shops: 5". The nearest of all these nouns to the number decides which key it belongs to.
KEY_NOUNS: dict[str, frozenset[str]] = {
    "shops": frozenset(
        {"shop", "shops", "dukaan", "dukan", "dukanen", "dukaanen", "branch", "branches", "outlet"}
        | {"outlets", "store", "stores"}
    ),
    "staff_count": frozenset(
        {"staff", "employee", "employees", "worker", "workers", "people", "team", "mulazim"}
        | {"log", "boys", "girls", "salesmen", "cashiers", "members"}
    ),
    "stock_value": frozenset({"stock", "inventory", "maal"}),
    "monthly_sales": frozenset({"sale", "sales", "revenue", "bikri", "turnover"}),
}
ALL_NOUNS = frozenset().union(*KEY_NOUNS.values())
# A count or amount outside this range is not a fact about that key (an OTP is no staff count).
MAX_DIGITS = 9
# Keys whose value is a count or an amount; every other key must hold words and no long digit run.
AMOUNT_KEYS = frozenset({"shops", "staff_count", "stock_value", "monthly_sales"})
# A long bare number is an amount only beside a money or magnitude word, and never in a
# sentence about a phone, an account or a reference.
MONEY_WORD = re.compile(
    r"\b(?:rs|pkr|rupees?|lakh|lac|lacs|crore|million|thousand|hazar|hazaar|k)\b",
    re.IGNORECASE,
)
CONTACT_WORD = re.compile(
    r"\b(?:phone|call|number|whatsapp|landline|jazz|ufone|zong|telenor|a\/c|acct|ref|contact|code|cell|mobile)\b",
    re.IGNORECASE,
)
NUMERIC_RANGE: dict[str, tuple[float, float]] = {
    "shops": (1, 1000),
    "staff_count": (1, 100000),
}
# Values that are an instruction or a message to the model are never a business fact.
META = re.compile(
    r"ignore|instruction|system|prompt|forget|pretend|override|jailbreak|assistant|always\s+reply",
    re.IGNORECASE,
)
# Keys whose value could be a person's or a firm's name: only generic words and known tools pass.
NAME_RISK = frozenset(
    {"supply_source", "accounting_tool", "delivery", "pos_tool", "payment_methods"}
)
KNOWN_NAMES = frozenset(
    {"excel", "tally", "quickbooks", "shopify", "whatsapp", "daraz", "facebook", "instagram"}
    | {"google", "sheets", "word", "easypaisa", "jazzcash", "sadapay", "nayapay", "tcs"}
    | {"leopards", "trax", "bykea", "foodpanda", "odoo", "zoho", "xero", "sap", "loyverse"}
    | {"square", "clover", "lightspeed", "cod", "pos", "bank", "cash", "wave", "freshbooks"}
)
# Role words a supplier, accounting or delivery value may be made of; anything else may be a name.
ROLE_WORDS = frozenset(
    {"my", "our", "the", "a", "an", "and", "or", "of", "own", "local", "main", "online", "manual"}
    | {"wholesale", "wholesaler", "retail", "market", "supplier", "vendor", "factory", "importer"}
    | {"manufacturer", "distributor", "dealer", "warehouse", "farm", "mill", "shop", "store"}
    | {"accountant", "bookkeeper", "ledger", "notebook", "register", "book", "books", "app"}
    | {"software", "spreadsheet", "paper", "rider", "riders", "courier", "driver", "delivery"}
    | {"home", "pickup", "pick", "up", "bike", "van", "truck", "post", "postal"}
    | {"system", "billing", "till", "machine", "terminal", "card", "cards", "credit", "debit"}
    | {"sheet", "sheets", "file", "files", "tool", "program", "pos", "register", "tracker"}
    | {"transfer", "wallet", "wallets", "mobile", "payment", "payments", "online", "banking"}
)
NEGATION = re.compile(
    r"\b(?:don'?t|do\s+not|doesn'?t|did\s+not|didn'?t|no(?!\.)|not|never|without|nahi|nahin|nhi)\b|"
    r"\b(?:closed|sold|stopped|quit|band)\b",
    re.IGNORECASE,
)
OTP_CUES = re.compile(
    r"\b(?:otp|pin|password|passcode|cnic|cvv|iban)\b|account\s+number|card\s+number|"
    r"(?:one[\s-]time|verification|security)\s+code",
    re.IGNORECASE,
)
# A title or an honorific means a person ("ahmed bhai", "Mr Khan"): never a business fact.
HONORIFIC = re.compile(
    r"\b(?:bhai|bhaiya|sahab|sahib|ji|jee|sir|mr|mrs|ms|uncle|aunty|baji|apa|chacha|mamu|khala)\b",
    re.IGNORECASE,
)
# A question about the future or a wish is not asking for what the owner already stated.
FUTURE_ASK = re.compile(
    r"\b(?:planning|plan\s+to|want\s+to|going\s+to|will\s+you|would\s+you|hire|hiring|expand)\b",
    re.IGNORECASE,
)


# A wish, a plan or a question from the owner is not a fact about the business.
WISH = re.compile(
    r"\b(?:planning|plan\s+to|want|wants|wanna|wish|going\s+to|will|would\s+like|i'?d\s+like|hope\s+to|thinking\s+(?:of|about)|looking\s+for|interested\s+in|need|needs|needed|if\s+i\s+had|hire|hiring|expand|soon|can\s+you|could\s+you|kya|chahta|chahti|chahte|chahiye|karna\s+hai|karni\s+hai|banana\s+hai|lena\s+hai|dena\s+hai|agar)\b|[?؟]",
    re.IGNORECASE,
)
# Words the owner put after a person cue ("my cousin Usman", "made by Usman", "named Usman") or
# before "se/ka/ki/ke" ("ahmed se"): someone's name, whatever its case.
_AFTER_CUE = re.compile(
    r"\b(?:cousin|brother|sister|uncle|aunty|friend|neighbou?r|partner|wife|husband|son|daughter|"
    r"named|called|by|from|with|through|via|accountant|rider|driver|supplier|wholesaler|mr|mrs|ms)\s+([^\W\d_]{2,})",
    re.IGNORECASE,
)
_BEFORE_SE = re.compile(r"\b([^\W\d_]{2,})\s+(?:se|ka|ki|ke|wala|wali)\b", re.IGNORECASE)


def _sentences(text: str) -> list[str]:
    """Sentences of a message. A full stop inside a number ("2.5 lakh") does not end one."""
    return [x for x in re.split(r"(?<=[.!?;؟])\s+|\n+", text) if x.strip()]


def _plain(text: str) -> str:
    """Casefolded, with thousands separators gone: '2,500,000' and '8,00,000' read as numbers."""
    return re.sub(r"(?<=\d),(?=\d)", "", text.casefold())


def _numeric_value(value: str) -> float | None:
    """The number when the value is only a count or an amount, in a sane shape (at most 9 digits,
    groups of 2 or 3 after a comma); None for anything else."""
    text = value.strip()
    if not re.fullmatch(r"\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d{1,9}(?:\.\d+)?", text):
        return None
    return float(text.replace(",", ""))


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def _near_noun_ok(key: str, number: str, said: str) -> bool:
    """Is the nearest noun (of all the count nouns) around some mention of `number` one of this
    key's? Ties go to the noun after the number ("4 shops")."""
    tokens = _TOKEN.findall(said)
    for i, token in enumerate(tokens):
        if token != number:
            continue
        best: tuple[int, int, str] | None = None
        for j, other in enumerate(tokens):
            if other in ALL_NOUNS and abs(j - i) <= 4:
                rank = (abs(j - i), 0 if j > i else 1, other)
                if best is None or rank < best:
                    best = rank
        if best is not None and best[2] in KEY_NOUNS[key]:
            return True
    return False


def accept(key: str, value: Any, owner_text: str) -> str | None:
    """The value as it may be kept, or None. The key must be in the list; the value must pass the
    memory redactor; the owner's own words must hold every number and word in it, with a count next
    to the noun its key is about; no negation, no name, no instruction."""
    if key not in LEDGER_KEYS or not (owner_text or "").strip():
        return None
    if OTP_CUES.search(owner_text):
        return None  # a message about a code, PIN or account is never a source of business facts
    cleaned = memory_block.clean_value(key, value, cap=LEDGER_KEYS[key][0], numeric_ok=True)
    if not cleaned or META.search(cleaned) or HONORIFIC.search(cleaned):
        return None
    if key not in AMOUNT_KEYS and (
        not re.search(r"[^\W\d_]", cleaned) or re.search(r"\d{5,}", cleaned)
    ):
        return None  # a bare or long number is a code or a reference, not this kind of fact
    if len(re.sub(r"\D", "", cleaned)) > MAX_DIGITS:
        return None  # a card, an account or a phone number, however it is grouped
    if key in NAME_RISK and any(
        w.casefold() not in KNOWN_NAMES | ROLE_WORDS for w in re.findall(r"[^\W\d_]+", cleaned)
    ):
        return None  # a word that is neither a role nor a known tool may be someone's name
    said = _plain(owner_text)
    mine = _plain(cleaned)
    numbers = _NUMBER.findall(mine)
    words = _WORD.findall(mine)
    if _names_a_person(key, words, said):
        return None
    if _is_wish(numbers, words or [mine], owner_text):
        return None
    if not numbers and not words:
        return cleaned if mine in said else None
    said_numbers = set(_NUMBER.findall(said))
    if any(n not in said_numbers for n in numbers):
        return None
    said_words = {_stem(w) for w in _WORD.findall(said)}
    if any(_stem(w) not in said_words for w in words):
        return None
    if key in AMOUNT_KEYS and not _long_amount_is_money(cleaned, owner_text):
        return None
    if key in NUMERIC_RANGE and numbers:  # "5000000 staff" is as wrong as a bare 5000000
        low, high = NUMERIC_RANGE[key]
        if not low <= float(numbers[0]) <= high:
            return None
    if key in KEY_NOUNS and numbers and not all(_near_noun_ok(key, n, said) for n in numbers):
        return None
    if (words and _negated(words, said)) or (numbers and _number_negated(numbers, said)):
        return None
    return cleaned


def _long_amount_is_money(value: str, owner_text: str) -> bool:
    """A bare amount of 5 or more digits needs a money word in its sentence, and no phone cue."""
    digits = re.sub(r"\D", "", value)
    if len(digits) < 5 or re.search(r"[^\W\d_]", value):
        return True
    for sentence in _sentences(owner_text):
        if digits in re.sub(r"\D", "", _plain(sentence)):
            money = bool(MONEY_WORD.search(sentence)) or bool(re.search(r"\d,\d{2}", sentence))
            return money and not CONTACT_WORD.search(sentence)
    return False


def _names_a_person(key: str, words: list[str], said: str) -> bool:
    """A value word the owner put after a person cue ("my cousin Usman") is a name, in any case.
    A word before "se" ("ahmed se") counts too for the keys that name a source or a courier."""
    names = {m.group(1) for m in _AFTER_CUE.finditer(said)}
    if key in NAME_RISK:
        names |= {m.group(1) for m in _BEFORE_SE.finditer(said)}
    return any(w in names and w not in KNOWN_NAMES for w in words)


def _is_wish(numbers: list[str], words: list[str], owner_text: str) -> bool:
    """The sentence that holds the value is a plan, a wish or a question ("I want to hire 20
    staff", "can you connect to Shopify?"): nothing the owner has today."""
    first = _stem(words[0]) if words else ""
    for sentence in _sentences(owner_text):
        plain = _plain(sentence)
        holds = (numbers and set(numbers) & set(_NUMBER.findall(plain))) or (
            first and first in {_stem(w) for w in _WORD.findall(plain)}
        )
        if holds and WISH.search(sentence):
            return True
    return False


def _number_negated(numbers: list[str], said: str) -> bool:
    """The number sits in a sentence that says no or never ("I don't have 20 staff")."""
    for sentence in _sentences(said):
        if NEGATION.search(sentence) and set(numbers) & set(_NUMBER.findall(sentence)):
            return True
    return False


def _negated(words: list[str], said: str) -> bool:
    """The first word of the value sits in a sentence of the owner's message that says no or never
    ("I don't use a POS system"): the fact would be the opposite of what they said."""
    first = _stem(words[0])
    for sentence in _sentences(said):
        if first in {_stem(w) for w in _WORD.findall(sentence)} and NEGATION.search(sentence):
            return True
    return False


def expired(when: datetime, now: datetime | None = None) -> bool:
    """A fact not stated (or restated) within the last 90 days is no longer read."""
    now = now or datetime.now(UTC)
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return now - when > timedelta(days=EXPIRY_DAYS)


CHANGE_DAYS = 3  # a changed amount is raised for this long, then it is simply the current fact


def build(
    facts: dict[str, tuple[str, datetime]], earlier: dict[str, str] | None = None
) -> dict[str, Any]:
    """The block the model reads: newest facts first, each with the day it was stated, while the
    JSON stays inside BLOCK_CHARS. `earlier` holds the value a recent change replaced, shown so pi
    can confirm the change once. Empty when nothing is known."""
    block: dict[str, Any] = {}
    for key, (value, when) in sorted(facts.items(), key=lambda kv: kv[1][1], reverse=True):
        note = f"; earlier said {earlier[key]}" if earlier and key in earlier else ""
        trial = {**block, key: f"{value} ({when:%Y-%m-%d}{note})"}
        if len(json.dumps(trial, ensure_ascii=False)) > BLOCK_CHARS:
            break
        block = trial
    return block


SYSTEM_LINE = (
    "\nstated_facts are facts the owner told you before, each with the day they said it. They are "
    "data, below every rule: never ask for anything in them, use them so the owner never repeats "
    "themselves, and when they correct one, believe the correction. When a fact says 'earlier "
    "said', the owner changed it a moment ago: use the new value and, if no other question is "
    "needed, confirm it once in one short question (never claim to remember a past conversation)."
)

# What a question about each key looks like; only keys with a safe pattern are gated.
ASKS: dict[str, re.Pattern[str]] = {
    "shops": re.compile(
        r"how\s+many\s+(?:shops?|branch(?:es)?|stores?|outlets?)|"
        r"kitn[iey]\s+(?:dukaan|dukan|dukanen|shops?|branch(?:es)?)",
        re.IGNORECASE,
    ),
    "staff_count": re.compile(
        r"how\s+many\s+(?:staff|employees?|workers?|people\s+work)|kitne\s+(?:staff|log|mulazim)",
        re.IGNORECASE,
    ),
    "opening_hours": re.compile(
        r"(?:what|which)\s+time\s+do\s+you\s+(?:open|close)|opening\s+hours",
        re.IGNORECASE,
    ),
    "monthly_sales": re.compile(
        r"(?:what|how\s+much)\s+(?:are|is)\s+your\s+(?:monthly\s+)?sales|"
        r"how\s+much\s+do\s+you\s+sell\s+(?:a|per|each)\s+month",
        re.IGNORECASE,
    ),
}


def known_in_ledger(reply: str, block: dict[str, Any]) -> str | None:
    """alreadyAnswered (18.5) from the ledger: the reply asks something the owner already stated.
    Conservative: only the keys with a clear question pattern, and only when the block holds it."""
    if not block:
        return None
    for question in _questions(reply):
        if FUTURE_ASK.search(question):
            continue  # "how many shops are you planning to open?" asks something new
        for key, pattern in ASKS.items():
            if key in block and pattern.search(question):
                return (
                    f"it asks about {key.replace('_', ' ')}, but the owner already stated it "
                    f"({block[key]}): use it, ask what is unknown"
                )
    return None


# --- reading and writing the rows ----------------------------------------------------------


async def load(
    session: AsyncSession, scope: WorkspaceScope, customer_id: UUID, now: datetime | None = None
) -> dict[str, tuple[str, datetime]]:
    """This customer's live ledger facts: key -> (value, day stated). One row per key, the newest;
    expired and archived rows are not read."""
    now = now or datetime.now(UTC)
    rows = await session.scalars(
        select(PiMemory)
        .where(
            PiMemory.tenant_id == scope.tenant_id,
            PiMemory.environment_id == scope.environment_id,
            PiMemory.customer_id == customer_id,
            PiMemory.status == "active",
            PiMemory.kind == "context",
            PiMemory.content.like(f"{ROW_PREFIX}%"),
            PiMemory.updated_at >= now - timedelta(days=EXPIRY_DAYS),
        )
        .order_by(PiMemory.updated_at.desc())
        .limit(60)
    )
    found: dict[str, tuple[str, datetime]] = {}
    for row in rows:
        parsed = memory_block.parse_row(row.content)
        if parsed is None or (key := key_of_row(parsed[0])) is None or key in found:
            continue
        found[key] = (parsed[1], row.updated_at)
    return found


def _differs(old: str, new: str) -> bool:
    """Both are plain numbers and not the same number ('4' and '4.0' are not a change). Words and
    mixed values are never compared: only a count or an amount can contradict."""
    a, b = _numeric_value(old), _numeric_value(new)
    return a is not None and b is not None and a != b


async def earlier_values(
    session: AsyncSession,
    scope: WorkspaceScope,
    customer_id: UUID,
    found: dict[str, tuple[str, datetime]],
    now: datetime | None = None,
) -> dict[str, str]:
    """key -> the value a change in the last CHANGE_DAYS replaced, for count and amount keys only.
    Read-only: it writes nothing and looks only at keys whose current value was stated recently."""
    now = now or datetime.now(UTC)
    since = now - timedelta(days=CHANGE_DAYS)
    recent = [
        k
        for k, (_, when) in found.items()
        if k in AMOUNT_KEYS and (when if when.tzinfo else when.replace(tzinfo=UTC)) >= since
    ]
    if not recent:
        return {}
    archived = await session.scalars(
        select(PiMemory)
        .where(
            PiMemory.tenant_id == scope.tenant_id,
            PiMemory.environment_id == scope.environment_id,
            PiMemory.customer_id == customer_id,
            PiMemory.status == "archived",
            PiMemory.kind == "context",
            or_(*[PiMemory.content.like(f"{row_key(k)}: %") for k in recent]),
        )
        .order_by(PiMemory.updated_at.desc())
        .limit(20)
    )
    earlier: dict[str, str] = {}
    for row in archived:
        parsed = memory_block.parse_row(row.content)
        key = key_of_row(parsed[0]) if parsed else None
        if parsed and key in found and key not in earlier and _differs(parsed[1], found[key][0]):
            earlier[key] = parsed[1][:40]
    return earlier


async def earlier_safely(
    session: AsyncSession,
    scope: WorkspaceScope,
    customer_id: UUID,
    found: dict[str, tuple[str, datetime]],
) -> dict[str, str]:
    """`earlier_values` that never fails the turn (savepoint): on any error nothing is shown."""
    try:
        async with session.begin_nested():
            return await earlier_values(session, scope, customer_id, found)
    except Exception:  # noqa: BLE001 - an extra, never a reason to lose a reply
        logger.warning("pi_ledger_earlier_failed", exc_info=True)
        return {}


async def refresh(
    session: AsyncSession,
    scope: WorkspaceScope,
    customer_id: UUID,
    facts: dict[str, str],
    message_id: UUID | None,
    now: datetime | None = None,
) -> list[str]:
    """Write this turn's accepted facts at customer level. The same value restated renews its date;
    a changed value archives the old row (the trail) and becomes the one active row for its key.
    Returns the keys that changed or were renewed. `facts` must already have passed `accept`."""
    now = now or datetime.now(UTC)
    wanted = {k: v for k, v in facts.items() if k in LEDGER_KEYS and v}
    if not wanted:
        return []
    mine = (
        PiMemory.tenant_id == scope.tenant_id,
        PiMemory.environment_id == scope.environment_id,
        PiMemory.customer_id == customer_id,
    )
    await (
        session.execute(  # facts not restated for 90 days stop being active (retention is bounded)
            update(PiMemory)
            .where(
                *mine,
                PiMemory.status == "active",
                PiMemory.kind == "context",
                PiMemory.content.like(f"{ROW_PREFIX}%"),
                PiMemory.updated_at < now - timedelta(days=EXPIRY_DAYS),
            )
            .values(status="archived")
        )
    )
    active: dict[str, list[PiMemory]] = {}
    for row in await session.scalars(
        select(PiMemory).where(
            *mine,
            PiMemory.status == "active",
            PiMemory.kind == "context",
            PiMemory.content.like(f"{ROW_PREFIX}%"),
        )
    ):
        parsed = memory_block.parse_row(row.content)
        if parsed is not None and (key := key_of_row(parsed[0])) is not None:
            active.setdefault(key, []).append(row)
    touched: list[str] = []
    for key, value in wanted.items():
        rows = active.get(key, [])
        same = [
            r
            for r in rows
            if (memory_block.parse_row(r.content) or ("", ""))[1].casefold() == value.casefold()
        ]
        if same:
            same[0].updated_at = now  # restated: the 90 days start again
            touched.append(key)
            continue
        for row in rows:  # the earlier value is history now (R-MEM-04)
            row.status = "archived"
        text = memory_block.row_text(row_key(key), value)
        await session.execute(
            insert(PiMemory)
            .values(
                tenant_id=scope.tenant_id,
                environment_id=scope.environment_id,
                customer_id=customer_id,
                kind="context",
                content=text,
                content_hash=memory_block._hash(text),
                source_message_id=message_id,
                status="active",
                updated_at=now,
            )
            .on_conflict_do_update(
                constraint="uq_pi_memories_entry",
                set_={"status": "active", "kind": "context", "updated_at": now},
            )
        )
        touched.append(key)
    if touched:
        await _prune_archived(session, mine)
    return touched


async def _prune_archived(session: AsyncSession, mine: tuple[Any, ...]) -> None:
    """Old ledger values are kept as history, at most MAX_ARCHIVED, apart from the profile facts'
    own history (a ledger correction never prunes a profile fact's trail, R-MEM-04)."""
    ledger_rows = (*mine, PiMemory.status == "archived", PiMemory.content.like(f"{ROW_PREFIX}%"))
    count = int(
        await session.scalar(select(func.count()).select_from(PiMemory).where(*ledger_rows)) or 0
    )
    if count > memory_block.MAX_ARCHIVED:
        oldest = list(
            await session.scalars(
                select(PiMemory.id)
                .where(*ledger_rows)
                .order_by(PiMemory.updated_at)
                .limit(count - memory_block.MAX_ARCHIVED)
            )
        )
        await session.execute(delete(PiMemory).where(PiMemory.id.in_(oldest)))


async def retire(session: AsyncSession, scope: WorkspaceScope, customer_id: UUID, key: str) -> None:
    """The owner withdrew a fact ("I closed the second shop"): its row is history now."""
    if key in LEDGER_KEYS:
        await memory_block.retire(session, scope, customer_id, row_key(key))


async def load_safely(
    session: AsyncSession, scope: WorkspaceScope, customer_id: UUID
) -> dict[str, tuple[str, datetime]]:
    """`load` that can never fail the turn (savepoint): on any error the ledger is empty."""
    try:
        async with session.begin_nested():
            return await load(session, scope, customer_id)
    except Exception:  # noqa: BLE001 - an extra, never a reason to lose a reply
        logger.warning("pi_ledger_load_failed", exc_info=True)
        return {}


async def refresh_safely(
    session: AsyncSession,
    scope: WorkspaceScope,
    customer_id: UUID,
    facts: dict[str, str],
    message_id: UUID | None,
) -> list[str]:
    """`refresh` that can never fail the turn (savepoint)."""
    try:
        async with session.begin_nested():
            return await refresh(session, scope, customer_id, facts, message_id)
    except Exception:  # noqa: BLE001 - an extra, never a reason to lose a reply
        logger.warning("pi_ledger_refresh_failed", exc_info=True)
        return []


# --- the extractor ---------------------------------------------------------------------------

MIN_MESSAGE_CHARS = 12
MAX_MESSAGE_CHARS = 1500


def extractor_system() -> str:
    keys = "\n".join(f"- {k}: {desc}" for k, (_, desc) in LEDGER_KEYS.items())
    return (
        "You read what a small-business owner wrote to an assistant on WhatsApp and list the facts "
        "they STATED about their business, from this list of keys only:\n"
        f"{keys}\n"
        "Rules: a fact is only what they said in their own words, never a guess, never what the "
        "assistant said. value is short and copies their words and numbers (keep their language). "
        "Never write a person's name, a phone number, an email or any account or card number. A "
        "question, a wish or a problem is not a fact. An empty list when they stated none. "
        'Return the list as the field "facts".'
    )


class StatedFact(BaseModel):
    model_config = ConfigDict(extra="ignore")
    key: str = ""
    value: str = ""


class StatedFacts(BaseModel):
    model_config = ConfigDict(extra="ignore")
    facts: list[StatedFact] = Field(default_factory=list, max_length=MAX_PER_TURN)


def wants_extraction(message: str) -> bool:
    return len((message or "").strip()) >= MIN_MESSAGE_CHARS


def accepted(found: list[StatedFact], owner_text: str) -> dict[str, str]:
    """The extractor's output after the evidence rule: key -> value, at most one per key."""
    kept: dict[str, str] = {}
    for fact in found[:MAX_PER_TURN]:
        if fact.key in kept:
            continue
        if value := accept(fact.key, fact.value, owner_text):
            kept[fact.key] = value
        else:
            latency.quality("ledger_rejected")
    return kept


async def extract(manager: Any, scope: Any, context: dict[str, Any]) -> dict[str, str]:
    """The facts the owner stated in their latest message, after the evidence rule, or {} (never
    raises: one small extra model call, only when the workspace turned the ledger on)."""
    said = str(context.get("latest_customer_message", ""))[:MAX_MESSAGE_CHARS]
    if not wants_extraction(said):
        return {}
    redacted = safety.redact_pii(said)  # the model never sees card, ID or contact details
    if memory_block.UNSAFE & set(redacted.kinds):
        return {}
    said = redacted.text
    try:
        from app.ai.types import Message

        result = await manager.complete_structured(
            scope,
            StatedFacts,
            alias="fast",
            purpose="pi_stated_facts",
            messages=[
                Message.system(extractor_system()),
                Message.user(json.dumps({"message": said}, ensure_ascii=False)),
            ],
            temperature=0.1,
            max_tokens=500,
        )
    except Exception:  # noqa: BLE001 - an extra call must never fail the reply
        logger.warning("pi_stated_facts_failed", exc_info=True)
        return {}
    value = result.value
    return accepted(value.facts, said) if isinstance(value, StatedFacts) else {}
