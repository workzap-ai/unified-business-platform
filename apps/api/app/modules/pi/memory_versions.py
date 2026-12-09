"""Version trail for a remembered fact (brief section 2: update, versioning, controlled deletion).

A staff correction no longer overwrites the text. The old row is archived (it stays as history,
never shown to the model: R-MEM-04) and a new active row replaces it, linked by `replaces_id`
with a growing `version`. `chain` returns every version of one memory in order; `forget` removes
the whole chain, so deleting a memory never leaves an older wording behind (R-PRIV-06).

Rules that keep the trail honest:
* a correction is staff text, so it passes the same checks as any stored fact: card, ID, phone and
  email are refused, a third party's name is replaced by a role (R-PRIV-04), and it may not be
  written in the ledger's own `key: value` form (that would imitate a stated fact);
* an archived row gives up its wording (its hash is salted), so going back to an earlier wording
  is a new version, never a reactivation: the trail stays a straight line with no loops;
* a memory can be corrected `MAX_CHAIN` times; after that the chain would be cut short, so the
  correction is refused instead (`forget` must always reach every version);
* one writer per customer at a time (the advisory lock pi's own memory writes take).
"""

import hashlib
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.pi import memory_block, safety, third_party
from app.modules.pi.models import PiMemory
from app.shared.errors import BusinessRuleViolation, Conflict
from app.shared.scope import WorkspaceScope

MAX_CHAIN = 50
TEXT_LIMIT = 500  # PiMemory.content is String(500)


def digest(content: str) -> str:
    return hashlib.sha256(content.encode()).hexdigest()


def clean_text(content: str) -> str:
    """The correction as it may be stored, or a refusal that says why."""
    text = " ".join((content or "").split())
    if not text:
        raise BusinessRuleViolation("MEMORY_EMPTY", "A memory cannot be empty")
    if memory_block.parse_row(text) is not None:
        raise BusinessRuleViolation(
            "MEMORY_FORMAT", "Write the memory as a plain sentence, not as a 'key: value' row"
        )
    if memory_block.PHONE_LIKE.search(text) or "@" in text or safety.redact_pii(text).kinds:
        raise BusinessRuleViolation(
            "MEMORY_PERSONAL_DATA",
            "Remove card, ID, phone, email and other personal details before saving",
        )
    return third_party.protect(text)[:TEXT_LIMIT]


def _mine(scope: WorkspaceScope) -> tuple[Any, ...]:
    return (
        PiMemory.tenant_id == scope.tenant_id,
        PiMemory.environment_id == scope.environment_id,
    )


async def _row(session: AsyncSession, scope: WorkspaceScope, row_id: UUID) -> PiMemory | None:
    row: PiMemory | None = await session.scalar(
        select(PiMemory).where(*_mine(scope), PiMemory.id == row_id)
    )
    return row


async def chain(session: AsyncSession, scope: WorkspaceScope, row: PiMemory) -> list[PiMemory]:
    """Every version linked to `row`, oldest first. Cycle-safe and capped."""
    seen: dict[UUID, PiMemory] = {row.id: row}
    current = row
    while current.replaces_id is not None and len(seen) < MAX_CHAIN + 1:  # back to the first
        earlier = await _row(session, scope, current.replaces_id)
        if earlier is None or earlier.id in seen:
            break
        seen[earlier.id] = earlier
        current = earlier
    frontier = list(seen)
    while frontier and len(seen) < MAX_CHAIN + 1:  # and forward to the latest
        later = await session.scalars(
            select(PiMemory).where(*_mine(scope), PiMemory.replaces_id.in_(frontier))
        )
        frontier = []
        for item in later:
            if item.id not in seen:
                seen[item.id] = item
                frontier.append(item.id)
    return sorted(seen.values(), key=lambda m: (m.version, m.created_at))


async def revise(
    session: AsyncSession, scope: WorkspaceScope, memory: PiMemory, content: str
) -> PiMemory:
    """Replace the current wording of `memory` with `content`; return the new current row.

    Only the current (active) version can be corrected. Saying what is already current is a
    no-op. Saying what another current memory of the customer already says is a conflict."""
    text = clean_text(content)
    await session.execute(
        select(
            func.pg_advisory_xact_lock(func.hashtextextended(f"pi_memory:{memory.customer_id}", 0))
        )
    )
    await session.refresh(memory)  # another writer may have moved it while we waited
    if memory.status != "active":
        raise Conflict("Only the current version of a memory can be corrected")
    if memory.version >= MAX_CHAIN:
        raise Conflict("This memory was corrected too many times; remove it and add it again")
    new_hash = digest(text)
    if new_hash == memory.content_hash:
        return memory
    other: PiMemory | None = await session.scalar(
        select(PiMemory).where(
            *_mine(scope),
            PiMemory.customer_id == memory.customer_id,
            PiMemory.content_hash == new_hash,
        )
    )
    if other is not None:
        if other.status == "active":
            raise Conflict("Pi already remembers exactly this")
        other.content_hash = digest(f"{other.content_hash}:{other.id}")  # old wording, now history
    memory.content_hash = digest(f"{memory.content_hash}:{memory.id}")
    memory.status = "archived"
    await session.flush()
    new = PiMemory(
        tenant_id=scope.tenant_id,
        environment_id=scope.environment_id,
        customer_id=memory.customer_id,
        kind=memory.kind,
        content=text,
        content_hash=new_hash,
        source_message_id=memory.source_message_id,
        status="active",
        replaces_id=memory.id,
        version=memory.version + 1,
    )
    session.add(new)
    await session.flush()
    return new


async def forget(session: AsyncSession, scope: WorkspaceScope, memory: PiMemory) -> int:
    """Hard-delete a memory with all its versions. Returns how many rows were removed."""
    ids = [m.id for m in await chain(session, scope, memory)]
    await session.execute(delete(PiMemory).where(*_mine(scope), PiMemory.id.in_(ids)))
    return len(ids)
