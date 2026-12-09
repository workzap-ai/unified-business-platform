"""Search and version history of what pi remembers (brief section 2). Read-only.

Both need `pi.memory.read` and follow conversation visibility: someone who cannot see every
inbox only finds memories of customers they have talked with. Memory text was redacted before it
was stored; nothing here returns more than the existing per-customer memory list does, plus the
earlier versions of a memory. Every call is bounded.
"""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.modules.access.dependencies import Scope, Session
from app.modules.customers.models import Customer
from app.modules.pi import memory_versions
from app.modules.pi.models import PiConversation, PiMemory
from app.modules.pi.service import PiService
from app.shared.errors import ResourceNotFound
from app.shared.workspace_repository import WorkspaceRepository, like_pattern

router = APIRouter(prefix="/pi/memory", tags=["pi-memory"])

SEARCH_LIMIT = 50


def _view(row: PiMemory, customer_name: str | None = None) -> dict[str, Any]:
    return {
        "id": row.id,
        "customer_id": row.customer_id,
        "customer_name": customer_name,
        "kind": row.kind,
        "content": row.content,
        "status": row.status,
        "version": row.version,
        "replaces_id": row.replaces_id,
        "created_at": row.created_at,
    }


async def _visible(service: PiService, scope: Scope, customer_id: UUID) -> bool:
    if scope.can("pi.inbox.all"):
        return True
    return await service.conversations.find(PiConversation.customer_id == customer_id) is not None


@router.get("/search")
async def search_memory(
    scope: Scope,
    session: Session,
    q: str = Query(min_length=2, max_length=100),
    customer_id: UUID | None = None,
    include_history: bool = False,
) -> dict[str, Any]:
    """Find memories by wording. Current ones by default; `include_history` adds old versions."""
    service = PiService(session, scope)
    await service.require("pi.memory.read")
    query = (
        WorkspaceRepository(session, PiMemory, scope)
        .select()
        .add_columns(Customer.name)
        .join(Customer, Customer.id == PiMemory.customer_id)
        .where(PiMemory.content.ilike(like_pattern(q.strip()), escape="\\"))
        .order_by(PiMemory.created_at.desc())
        .limit(SEARCH_LIMIT)
    )
    if customer_id is not None:
        query = query.where(PiMemory.customer_id == customer_id)
    if not include_history:
        query = query.where(PiMemory.status == "active")
    if not scope.can("pi.inbox.all"):
        mine = service.conversations.select().with_only_columns(PiConversation.customer_id)
        query = query.where(PiMemory.customer_id.in_(mine))
    rows = (await session.execute(query)).all()
    return {
        "query": q.strip(),
        "limit": SEARCH_LIMIT,
        "items": [_view(memory, name) for memory, name in rows],
    }


@router.get("/{memory_id}/history")
async def memory_history(memory_id: UUID, scope: Scope, session: Session) -> dict[str, Any]:
    """Every version of one memory, oldest first, with which one is current."""
    service = PiService(session, scope)
    await service.require("pi.memory.read")
    row = await session.scalar(
        select(PiMemory).where(
            PiMemory.tenant_id == scope.tenant_id,
            PiMemory.environment_id == scope.environment_id,
            PiMemory.id == memory_id,
        )
    )
    if row is None or not await _visible(service, scope, row.customer_id):
        raise ResourceNotFound
    versions = await memory_versions.chain(session, scope, row)
    return {"id": memory_id, "versions": [_view(v) for v in versions]}
