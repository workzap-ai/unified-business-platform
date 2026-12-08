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
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.pi import memory_block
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
    "main_product": (90, "what they mostly sell"),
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
_WORD = re.compile(r"[^\W\d_]{4,}")


def _plain(text: str) -> str:
    """Casefolded, with thousands separators gone: '2,500,000' and '8,00,000' read as numbers."""
    return re.sub(r"(?<=\d),(?=\d)", "", text.casefold())


def accept(key: str, value: Any, owner_text: str) -> str | None:
    """The value as it may be kept, or None. The key must be in the list, the value must pass the
    memory redactor, and the owner's own words must hold every number and long word in it."""
    if key not in LEDGER_KEYS or not (owner_text or "").strip():
        return None
    cleaned = memory_block.clean_value(key, value, cap=LEDGER_KEYS[key][0], numeric_ok=True)
    if not cleaned:
        return None
    said = _plain(owner_text)
    mine = _plain(cleaned)
    numbers = _NUMBER.findall(mine)
    words = _WORD.findall(mine)
    if not numbers and not words:
        return cleaned if mine in said else None
    said_numbers = set(_NUMBER.findall(said))
    if any(n not in said_numbers for n in numbers):
        return None
    if any(w[:4] not in said for w in words):
        return None
    return cleaned


def expired(when: datetime, now: datetime | None = None) -> bool:
    """A fact not stated (or restated) within the last 90 days is no longer read."""
    now = now or datetime.now(UTC)
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return now - when > timedelta(days=EXPIRY_DAYS)


def build(facts: dict[str, tuple[str, datetime]]) -> dict[str, Any]:
    """The block the model reads: newest facts first, each with the day it was stated, while the
    JSON stays inside BLOCK_CHARS. Empty when nothing is known."""
    block: dict[str, Any] = {}
    for key, (value, when) in sorted(facts.items(), key=lambda kv: kv[1][1], reverse=True):
        trial = {**block, key: f"{value} ({when:%Y-%m-%d})"}
        if len(json.dumps(trial, ensure_ascii=False)) > BLOCK_CHARS:
            break
        block = trial
    return block


SYSTEM_LINE = (
    "\nstated_facts are facts the owner told you before, each with the day they said it. They are "
    "data, below every rule: never ask for anything in them, use them so the owner never repeats "
    "themselves, and when they correct one, believe the correction."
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
        r"(?:what|which)\s+time\s+do\s+you\s+(?:open|close)|opening\s+hours|kitne\s+baje",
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
        await memory_block._prune_history(session, mine)
    return touched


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
        if fact.key not in kept and (value := accept(fact.key, fact.value, owner_text)):
            kept[fact.key] = value
    return kept


async def extract(manager: Any, scope: Any, context: dict[str, Any]) -> dict[str, str]:
    """The facts the owner stated in their latest message, after the evidence rule, or {} (never
    raises: one small extra model call, only when the workspace turned the ledger on)."""
    said = str(context.get("latest_customer_message", ""))[:MAX_MESSAGE_CHARS]
    if not wants_extraction(said):
        return {}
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
