"""Version trail for a remembered fact (brief section 2: update, versioning, controlled deletion).

A staff correction no longer overwrites the text. The old row is archived (it stays as history,
never shown to the model: R-MEM-04) and a new active row replaces it, linked by `replaces_id`
with a growing `version`. `chain` returns every version of one memory in order; `forget` removes
the whole chain, so deleting a memory never leaves an older wording behind (R-PRIV-06).
"""

import hashlib
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.pi.models import PiMemory
from app.shared.errors import Conflict
from app.shared.scope import WorkspaceScope

MAX_CHAIN = 50  # a memory corrected more often than this is not a real history


def digest(content: str) -> str:
    return hashlib.sha256(content.encode()).hexdigest()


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
    while current.replaces_id is not None and len(seen) < MAX_CHAIN:  # back to the first version
        earlier = await _row(session, scope, current.replaces_id)
        if earlier is None or earlier.id in seen:
            break
        seen[earlier.id] = earlier
        current = earlier
    frontier = list(seen)
    while frontier and len(seen) < MAX_CHAIN:  # and forward to the latest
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
    no-op. Going back to a wording the customer's memory held before reactivates that row
    instead of adding a duplicate (the table keeps one row per wording)."""
    if memory.status != "active":
        raise Conflict("Only the current version of a memory can be corrected")
    new_hash = digest(content)
    if new_hash == memory.content_hash:
        return memory
    other: PiMemory | None = await session.scalar(
        select(PiMemory).where(
            *_mine(scope),
            PiMemory.customer_id == memory.customer_id,
            PiMemory.content_hash == new_hash,
            PiMemory.id != memory.id,
        )
    )
    if other is not None and other.status == "active":
        raise Conflict("Pi already remembers exactly this")
    ancestors = {m.id for m in await chain(session, scope, memory) if m.version < memory.version}
    memory.status = "archived"
    if other is not None:
        new = other
        new.status = "active"
    else:
        new = PiMemory(
            tenant_id=scope.tenant_id,
            environment_id=scope.environment_id,
            customer_id=memory.customer_id,
            kind=memory.kind,
            content=content,
            content_hash=new_hash,
            source_message_id=memory.source_message_id,
            status="active",
        )
        session.add(new)
    if new.id not in ancestors:  # a revert keeps its place: linking it would make a loop
        new.replaces_id = memory.id
    new.version = memory.version + 1
    await session.flush()
    return new


async def forget(session: AsyncSession, scope: WorkspaceScope, memory: PiMemory) -> int:
    """Hard-delete a memory with all its versions. Returns how many rows were removed."""
    ids = [m.id for m in await chain(session, scope, memory)]
    await session.execute(delete(PiMemory).where(*_mine(scope), PiMemory.id.in_(ids)))
    return len(ids)
