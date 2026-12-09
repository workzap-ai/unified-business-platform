# Product knowledge registry (slice 5): design and what is missing

Status: DESIGN ONLY. Nothing here is built. No product facts are written because none were supplied.

## Decision
Do not add a second store. The Knowledge store already holds per-workspace sources, documents and
searchable chunks, loaded into the prompt by relevance (`apps/api/app/modules/pi/knowledge.py`,
models `KnowledgeSource`, `KnowledgeDocument`, `KnowledgeChunk`). The registry is a convention on
top of it: one source of kind `catalog` named "Workzap products", one document per product.

## What the existing store does not give us (the real work, once content exists)
- **Versions.** A document is deduplicated by content hash; an edit is a new document with no trail.
  Needed: a version number and the previous version kept, as `pi_memories` now does (migration 0085).
- **An owner-facing check** that the four products each have a current document, and when each was
  last reviewed.
- **A relevance test** (like `tests/unit/test_pi_memory_recall_baseline.py`) so a question about
  "confirming Shopify orders" finds the Order Confirmation document and not Nori's.

## Inputs needed from the owner (not in the repo; verified by search on 2026-12-09)
For each of Nori, Order Confirmation, Multi-Store Manager, Ops Hub, a fact sheet with:
1. What it is, in two sentences, and who it is for.
2. What it does and what it does NOT do.
3. Plans and prices (pi never prices a quote; list prices only if the owner says they are public).
4. Setup steps and what the customer must provide.
5. Known limits, integrations, and who to hand over to.
6. The date and the person who approved the text.

Until these exist, pi must keep saying it will check with the team, never guess a product fact.
Nori support facts come from nori's own read-only door (`nori-support.md`), not from this registry.
