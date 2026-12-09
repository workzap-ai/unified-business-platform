# pi central intelligence: source-based audit (Phase 0)

Date: 2026-12-09. Repo state audited: `origin/main` at `bbdd7f1a`. Scope: the "Central Intelligence
Brain" master plan (one brain, one shared memory, every channel and product).

How to read this: every row says WORKING, PARTIAL, MISSING or BROKEN. **V** means the author
opened the source and confirmed the claim. **A** means a read-only audit agent reported it with a
file reference and it was not re-checked. Nothing here was run in production except where stated.
This audit is source-based; no feature is reported as done because a page or document exists.

## Headline

The brief asks for "one brain, one shared memory". The code already has **one memory store**
(`pi_memories`, decisions, problems, rejections, read through the single door
`shared_memory.brief` and `context_memory.build_context`) and **one WhatsApp pipeline**. What it
does not have is one decision layer for every channel, semantic memory retrieval, automatic
identity linking across channels, a product registry, or an owner dashboard for routing, tools and
evaluation. The work is to close those gaps inside the existing modules, not to build a second pi.

## 1. Core and orchestration

| Item | Status | Evidence |
|---|---|---|
| One entry for WhatsApp messages | WORKING (V) | `pi/runtime.py:899` `process_pi_event`, called from webhook, replay, sweep and health paths |
| One decision layer for all channels | PARTIAL (V) | WhatsApp splits into brain-mode `compose_service_turn` and the generic `route_message` graph (`runtime.py:1709-1771`). Meetings (`pi_meetings/voice.py`, `room_agent*.py`), the staff assistant (`pi_saas/assistant.py`) and the portal (`pi_customer/`) are separate pipelines that share only the memory door |
| Intent classification | PARTIAL (V/A) | Brain mode hard-codes `"intent": "requirement"` (`runtime.py:1712`, V). Generic graph labels end in `unknown`, with no continuation, correction or casual label (`graph.py:15-27`, A). Brain mode uses scattered detectors (`owner_intents.py`, `ask_classifier.py`, `smalltalk.py`, `message_signals.py`) |
| Greeting handling | WORKING, not fully traced (A) | Fixed greeting reply (`service_conversation.py:2606`). Not proven that no route turns a greeting into a report |
| Tool layer on the live path | PARTIAL (V) | `ToolRegistry` is used on the generic path (`runtime.py:1880`, `agents.py`). The brain-mode pipeline (`service_conversation.py`, 7,600+ lines) was not shown to call tools (A, could not verify) |

## 2. Shared memory

| Memory layer / capability | Status | Evidence |
|---|---|---|
| User / customer memory | WORKING (A) | `pi_memories` (`pi/models.py:441`): kind, content, `content_hash`, `source_message_id`, status, `replaces_id`, `version` |
| Conversation memory | WORKING (A) | `pi_conversations.summary`, `service_brief`, `pi_messages` |
| Organisation memory | PARTIAL (A) | `pi_businesses`, profile facts; business-level facts shared only when `shares_with_business` is set |
| Project / problem memory | WORKING (A) | `pi_problems`, revisions, links, solutions |
| Decision memory | WORKING (V) | `pi_decisions` with `supersedes_id`, `pi_rejections`; read by `context_memory` through `read_decisions` (`context_memory.py:1263`) |
| Task memory | PARTIAL (A) | `pi_tasks`, `pi_open_items` exist; not seen in chat context |
| Technical memory | MISSING (A) | No table or module found |
| Meeting memory | PARTIAL (V/A) | Approved meeting points reach memory only through `brain_bridge.approve`; decisions are written with `memory_ledger.record_decision` (V), so the chat reads them. Summaries, chapters and `earlier_calls` are read only inside meetings (A) |
| Knowledge memory | WORKING (A) | knowledge sources, documents, chunks |
| Semantic retrieval of memory | MISSING (A) | `pi_memories` stores no vector. pgvector search covers knowledge chunks only, is off by default (`semantic_search_enabled`) and is not used in brain mode |
| Relevance-based recall | PARTIAL (A) | Fixed 60 rows (`memory_block.py:270-282`) plus lexical re-rank (`memory_rank.py`), capped near 1,800 characters (`shared_memory.py`) |
| Duplicate detection | WORKING (A) | unique `content_hash` per customer |
| Versioning | WORKING (V) | staff corrections archive the old row and link a new one (`memory_versions.py`, migration 0085, deployed 2026-12-09); pi's own corrections archive too |
| Consolidation | MISSING (A) | only history pruning (`memory_block._prune_history`) |
| Contradiction detection | PARTIAL (A) | numeric change detection in the ledger only |
| Source and confidence | PARTIAL (A) | `source_message_id` and owner-said vs pi-guess status in context; no confidence column on `pi_memories` |
| Expiry and retention | PARTIAL (A) | 90-day expiry for ledger facts; recording retention in `pi_meetings/retention.py`; nothing for other rows |
| Correction by the person | PARTIAL (A/V) | owner corrections in chat go through the ledger; staff routes `PATCH/DELETE /pi/memory/{id}`; Memory tab on the owner brain page (V, live) |
| Erasure | WORKING (A/V) | `brain_erase.py`; `memory_versions.forget` removes a whole version chain |

## 3. Identity and isolation

| Item | Status | Evidence |
|---|---|---|
| WhatsApp number to customer | PARTIAL (A) | `resolve_whatsapp` matches `whatsapp_id` OR `phone` in the workspace (`customers/service.py:228-234`); if two rows match, one is returned: risk of a wrong merge (medium) |
| WhatsApp customer to video room | MISSING, manual only (V) | A staff member sets `customer_id` on the room (`room_routes.py`). No code in `pi_meetings` resolves a customer by phone or call identity (`resolve_whatsapp` has no caller there) |
| Guest confirmation before using memory | WORKING (A) | "Am I speaking with <name>?" and a clear yes (`voice.py`, `meeting_memory.py` docstring) |
| Tenant, environment and customer scoping | WORKING in files read (A) | every memory query filters tenant, environment, customer; isolation tests exist (`test_pi_isolation_core.py`, `test_pi_brain_isolation.py`, `test_isolation_matrix.py`) |
| Portal identity | PARTIAL (A) | phone and OTP session only, separate from other channels |

## 4. Channels

| Item | Status | Evidence (all A unless marked) |
|---|---|---|
| WhatsApp inbound, signature, idempotency | WORKING | Kapso HMAC-SHA256 with `compare_digest`; three unique-key layers (`webhook_routes.py`, `connections.py`) |
| Retries and no replay of a send | WORKING | replies committed before send; stuck sends become `DELIVERY_UNCONFIRMED` plus handoff |
| Templates and the 24-hour window | WORKING | `runtime.py:2374-2434`, `template_sends.py` |
| Delivery tracking | PARTIAL | monotonic status; a failure stores only `WHATSAPP_REJECTED`, not the provider's reason |
| Voice notes | WORKING | transcript or `manager.transcribe` |
| Human handoff | WORKING | keyword, policy and tool-failure triggers |
| Resolution tracking | PARTIAL | no explicit "resolved" lifecycle found |
| Conversation history seen by the model | PARTIAL | last 20 messages and a model-written rolling summary (`service_conversation.py:4645-4659`) |
| Video rooms (Stream), live STT and TTS | WORKING | `room_provider.py`, `room_speech.py`, aliases `stt_live` |
| Interruption handling | WORKING | chunked audio re-checked per chunk (`room_speech.py:1021`) |
| Recording consent and retention | WORKING | `record_video` flag plus join-page agreement; `retention.py` |
| Screen understanding | PARTIAL | one redacted sentence per look, 6 s sampling, off unless `PI_ROOM_SEE_SCREEN=1`; no visual question answering |
| Meeting summaries, chapters, action items | WORKING | `chapters.py`, insights with owner and due text |
| Meeting to memory | WORKING, reviewer-gated | only `brain_bridge.approve`; one caller; no auto-approval found |
| Room to WhatsApp continuity | PARTIAL | approved problems and decisions only; summaries, chapters, earlier-call notes and transcripts never reach the chat |
| WhatsApp to room continuity | PARTIAL | structured records via `shared_memory.brief` when the room is linked; the raw chat history is not given to the room |
| Customer-facing web chat | MISSING | the portal has no chat endpoint; the assistant is staff-only and read-only |
| Follow-up target | PARTIAL | `brain_bridge._conversation` attaches to the customer's latest conversation, not necessarily the active one |

## 5. Models, tools, products, dashboard

| Item | Status | Evidence |
|---|---|---|
| Provider adapters (OpenAI, Gemini, Anthropic, Groq) | WORKING (A) | `ai/providers/*.py`, none are stubs |
| Routing | PARTIAL (A) | logical aliases; one global provider order (`core/config.py:268-277`), not per task or per workspace; no capability registry; no routing UI |
| Failover, timeouts, circuit health | WORKING (A) | `ai/manager.py`, `ai/health.py` |
| Cost and latency metering | WORKING (A) | `AIUsageEvent`, `spend_watch.py`; price table has no Anthropic, gpt-5.4 or gemini-3.5 entries, so cost may not be estimated for them |
| Output validation | WORKING (A) | `complete_structured` with Pydantic |
| Secret management | WORKING (A) | operator keys encrypted at rest (`platform_config.py`) |
| Tool runner (permission, confirmation, audit) | WORKING (A) | `tools/base.py`, `tools/registry.py`, `PiToolCall` rows |
| Research | WORKING, opt-in (V) | `web_research.py`; weekly watch run by hand for Workzap kept 10 findings (2026-12-09) |
| Product knowledge registry (Nori, Order Confirmation, Multi-Store Manager, Ops Hub) | MISSING (V) | no table or module; no mention of Ops Hub or Multi-Store in code or docs; Nori is bespoke code (`pi_saas/nori_*`) |
| Owner dashboard: model routing, tool execution, channel performance, evaluation results | MISSING (A) | no UI found; analytics, brain-health, review, memory and research-watch pages exist |
| Jobs, logging, CI | WORKING (A) | 22 cron jobs; JSON logs; optional Sentry; CI with lint, types, migrations cycle, tests, audits, repo-health |
| Evaluation | PARTIAL (A) | `evalkit/` (replay, scorers, human review, labelled cases), golden and red-team tests; rule and replay based; no end-to-end memory-recall benchmark |

## 6. Problems found

| Severity | Problem | Status |
|---|---|---|
| Medium | `resolve_whatsapp` can return one of two matching customers | A |
| Medium | `/webhooks/nori-send` has no timestamp or nonce: a signed body can be replayed | A |
| Medium | Research watch cron at 04:11 UTC did not leave a result on 2026-12-09; code, key and search all work when run by hand; cause unknown (no worker log history). Logging added in `bbdd7f1a`; confirm after the next run | V |
| Low-medium | Meeting follow-ups attach to the latest conversation | A |
| Low | Failed WhatsApp send keeps only a generic code | A |
| Low | Several parallel memory modules and two staff assistants (`pi_saas/assistant.py`, `workspace_agent/assistant.py`) with no single "central intelligence" status | A |
| Fixed | Research watch tab called a doubled `/api/v1` path (live bug, fixed in `8a9c39f7`) | V |
| Fixed | Staff memory corrections overwrote text with no history and no personal-data check | V, fixed in 0085 work |

## 7. Plan: build only the real gaps, smallest first

Each slice is built in the existing modules, tested (unit and integration), reviewed by the
`rule-auditor`, and pushed to `main` only after that. Order by value against the brief's
cross-channel example:

1. **Identity link (WhatsApp customer to room and meeting).** Resolve the customer from the
   invited phone or the portal session, offer it to staff for confirmation, never auto-trust a
   guest (the "Am I speaking with" rule stays). Fix the two-match ambiguity in `resolve_whatsapp`.
2. **Room to chat continuity.** Let the chat context read the approved summary and action items of
   the customer's meetings, through `context_memory` (data below the rules), and attach follow-ups
   to the active conversation.
3. **Relevance recall for memory.** Rank memory by the current message across past conversations;
   semantic vectors for `pi_memories` only if the lexical ranker is shown to miss in tests.
4. **Intent layer.** One classifier with continuation, correction, casual and complaint labels,
   used by both the brain and generic paths, with the greeting rule tested.
5. **Product knowledge registry.** Versioned product and capability records (Nori, Order
   Confirmation, Multi-Store Manager, Ops Hub), loaded by relevance, never one giant prompt.
6. **Owner dashboard additions.** Model routing and cost, tool execution, channel performance,
   evaluation results, all from real tables (`AIUsageEvent`, `PiToolCall`, evalkit).
7. **Evaluation baseline.** A cross-channel and memory-recall test set with measured baselines
   before any target is set.

Non-goals until the above is measured: new model providers, a second memory store, training
claims. Production deploys stay a separate authorisation.

## 8. What was not audited

The web pages' "real vs demo" status, the contents of `evalkit/report.py`, the whole of
`service_conversation.py`, the Shopify app repositories, and anything outside this repository.
