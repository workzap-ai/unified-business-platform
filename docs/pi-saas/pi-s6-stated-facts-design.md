# B6 S6: stated-facts ledger (design, 2026-12-07)

Status: BUILT 2026-12-08 behind `response_rules.brain.stated_facts` (default off), uncommitted. Owner
approved the design, reuse of `pi_memories` and a 90-day expiry. The draft key list was used as is.
Not measured with a real model; the flag stays off until it is. Code: `ledger.py`; tests:
`tests/unit/test_pi_stated_facts.py`, `tests/integration/test_pi_stated_facts_store.py`.
Deviation from the plan below: the facts come from their own small extractor call (like
`extract_wants`), not from `SimpleNote`, because `SimpleNote` only runs when no problem was noted.
It is one extra fast-model call per message of 12+ characters, only when the flag is on. Background: `pi-b6-root-causes.md` cause 5.

## Problem

pi re-asks facts the owner already gave when the fact is not one of the 10 memory keys (shops,
stock value, tools beyond `current_tools`, staff attendance, supplier, opening hours). Those facts
live only in the 20-message window or inside a problem record. Memory is written only from the
model's `customer_profile` output; no code reads the owner's text.

## Finding that changes the plan: no new table

`pi_memories` (`PiMemory`, `models.py:441`) already has what a ledger needs:

| ledger need | already in `pi_memories` |
|---|---|
| key, value | `content` = `key: value` (`memory_block.parse_row`, key pattern `[a-z_]{2,20}`) |
| source message | `source_message_id` |
| date | row timestamps from `WorkspaceRow` (to verify before build) |
| tenant and environment scope | `workspace_args`, scoped FK to `customers` |
| correction history | status `archived`, `MAX_ARCHIVED` = 30 (R-MEM-04) |
| erase | `memory_block.forget`, called from `erase_customer` (R-PRIV-06) |
| redaction | `memory_block.clean_value` (card, ID, contact, health, pay refused) |
| person vs business level | `FACTS` level; business facts shared inside one business (R-MEM-06) |

So S6 is **no migration**, which removes the prod-database step and the Neon paste.

What the table does NOT give us, and the design must add in code:

1. Keys beyond the fixed 10. `FACT_KINDS` and `FACTS` are closed lists; `load` ignores other keys.
2. A prompt budget. The block is capped at `BLOCK_CHARS` = 700, already mostly used by the 10 keys.
3. A writer that is not the model's `customer_profile` field.

## Design

### Data
- Rows use `kind = "context"` with keys prefixed `fact_` (for example `fact_shops`,
  `fact_stock_value`). The prefix keeps them apart from the 10 profile keys, so existing readers
  (`load`, `facts_of`, R-MEM-02) are unchanged and old rows stay valid.
- Allowed keys come from a small fixed list in code (`LEDGER_KEYS`, about 12 to start, each with a
  length cap and a level). Free-form keys are refused: it keeps the store reviewable and stops the
  model inventing keys. Anything outside the list is dropped, not stored.
- Value passes `clean_value` unchanged. Roles, never third-party names (R-PRIV-04).

### Write path
- Extend the extractor that already runs per turn (`problem_extract.SimpleNote`, S2) with an
  optional `stated_facts: [{key, value}]`. One call, no extra model cost. Only keys in
  `LEDGER_KEYS` are accepted.
- Evidence rule: a fact is kept only if its value appears in the owner's own message text
  (normalised substring or number match). This is the hallucination guard: the model cannot
  write a fact the owner did not say. Facts failing the check are dropped and counted.
- Correction: same key, new value archives the old row (existing R-MEM-04 path).
- Opt-in per workspace: `response_rules.brain.stated_facts` (bool, default off), registered in
  `policy.py` next to `fact_ask`. Off means today's behaviour exactly.

### Read path
- A separate block `stated_facts` in the context, capped at 400 characters, ranked by recency and
  by relevance to the open problem. It is NOT merged into the 700-character `what_i_know` block, so
  the profile block keeps its budget.
- Sits below the rules like all memory; `SYSTEM_LINE` wording already covers "never ask for
  anything in it".
- Enforcement in code, not only prompt: extend `reply_gates.known_in_record` or add a sibling gate
  that sends back a question whose `LEDGER_KEYS` fact is already held (same pattern as the S5
  gates, same `fact_ask` switch).

### Safety and rules
- Non-negotiables untouched: no rule, gate or flow state reads the ledger to loosen anything.
  The ledger is data, below the rules.
- Not learnable: ledger rows are never fed to `learning*` / `experience_*` (they are per-customer
  facts, not examples). Redaction check before any future use.
- Tenant isolation: every query uses `mine(...)` scope (tenant, environment, customer). A
  two-tenant leak test is part of the build; it also closes the gap noted in the root-cause doc
  (memory and profile have no two-tenant test).
- Erase: covered by `forget`; a test proves a ledger row is gone after `erase_customer`.

## Build plan (each step test-first, flag off by default)

1. `ledger.py`: `LEDGER_KEYS`, `accept(key, value, owner_text)` with the evidence rule. Unit tests,
   including hallucinated value, other-language digits, PII values, unknown key.
2. Extractor field plus persistence through `memory_block` helpers. Integration test on the
   disposable DB (carry across a new conversation, correction archives, erase clears).
3. Read block and prompt wiring, capped at 400 characters.
4. Re-ask gate for ledger keys, behind `fact_ask`. Unit plus `rule_index.json` row.
5. Two-tenant isolation test.
6. Held-out replay: the Artwing chat (G56) on the disposable DB. Real-model sweep only after the
   owner approves the spend (small 30-sample first).

## Risks and open questions

- Extractor accuracy: more output fields can lower accuracy on the existing fields. Measure the
  S2 held-out set before and after.
- Evidence rule and languages: Roman Urdu and number words ("do dukaan") need normalisation, or
  true facts are dropped (safe failure, but reduces recall).
- Stale facts: no expiry yet. Proposal: show the date in the block and let a later turn's
  correction win; revisit after measurement. Needs an owner decision on a 30 or 90 day soft expiry.
- Which keys (`LEDGER_KEYS`) matter most is a product call. Draft list: shops, stock_value,
  staff_count, opening_hours, supplier, pos_tool, accounting_tool, monthly_sales, payment_methods,
  delivery_method, busiest_time, main_product.
- Spec: check `pi-brain-v3.pdf` Book 5 memory chapters before build; if they disagree with this
  design, the spec wins.

## Decisions needed from the owner

1. Approve "no new table, reuse `pi_memories`" (this design) over a dedicated ledger table.
2. Approve or edit the draft `LEDGER_KEYS` list.
3. Soft expiry for stale facts: none, 30 days or 90 days.
