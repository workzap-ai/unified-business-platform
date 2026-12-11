# pi: where it stands, and what to do next (research of 34 open-source repos)

Date: 2026-12-11. Written for the Workzap owner and engineers deciding the next pi work.
Sources: our own repo (verified), our measured baselines, and the README / docs / GitHub API of 34
open-source projects read on 2026-12-11. Last-commit dates in the research are mostly UNVERIFIED.

## 1. Our own audit first

### What is verified as built (pushed to main, tests pass on the disposable database)
- Since 2026-11-01: 229 commits to pi and the meeting modules (99 features, 69 fixes).
- This round (2026-12-08 to 2026-12-09), slices 1-7 of the central-intelligence plan:
  identity link with a staff-confirmed phone suggestion; approved meeting items reach the chat;
  versioned memory with search and whole-chain delete (migration 0085, live); one intent label for
  both paths; an operations view of model cost, tool outcomes and channels; evaluation baselines.

### Is pi "more intelligent" now? The honest answer
- **More connected and more careful: yes, verified.** pi now remembers across meetings and chat,
  keeps corrections with their history, and every reply still passes the code linter and gates.
- **Better answers from the model: NOT measured.** No real-model sweep was run in this round, and
  evaluation results are not stored anywhere, so there is no before/after number for answer quality.
- **Measured weak spots:**
  | Area | Measured | Meaning |
  |---|---|---|
  | Memory recall, paraphrase | top-3 hit 2/8 | pi misses a fact when the question uses different words |
  | Phone identity, local format | 0/2 | "0300..." never matches a WhatsApp id |
  | Intent label | not used for routing yet | the label is logged only |
  | Product knowledge | missing | no fact sheets for Order Confirmation, Multi-Store Manager, Ops Hub |
  | Pre-existing test failure | 1 golden test | `test_g4_a_request_for_an_app_while_describing_returns_to_listening` |

## 2. What the 34 repos teach (what big platforms do that pi does not)

Read: mem0, Letta, Graphiti/Zep, LangMem, Cognee, Supermemory, A-mem, MemoryOS, MemOS, Memori
(memory); LangGraph, OpenAI Agents SDK, CrewAI, AG2, Pydantic AI, smolagents, DSPy, promptfoo,
Langfuse, DeepEval, Ragas (orchestration and evaluation); Parlant, Rasa, Botpress, Pipecat, LiveKit
Agents, Chatwoot, Dify, Flowise, n8n, Langflow, Guardrails AI, NeMo Guardrails, LLM Guard (support,
voice and guardrails).

**Main finding: none of them should replace pi's core.** pi's code linter, 22-state flow and
decision gates already do what Parlant, Rasa and NeMo describe, and none of the 34 enforces pi's
specific rules (one question and it is last, no price while listening). Several conflict with pi's
rules out of the box: mem0's documented API has no delete (erasure), Graphiti and MemOS need a new
graph database, hosted products send customer text to a third party, Flowise and LLM Guard are
archived, Dify and n8n have custom licences. **Take techniques, not libraries.**

Note on "trained AI": these platforms do not retrain models on customer chats. They improve through
memory, evaluation, guardrails and prompt optimisation. pi follows the same path (learning stays
frozen unless the owner turns it on).

## 3. Recommendations, in order

Each is a technique to build inside pi's own Postgres code. Cost is the engineering effort.

| # | Recommendation | Learned from | Fixes | Cost | Needs approval |
|---|---|---|---|---|---|
| 1 | **Store evaluation results** (a dataset, cases and a stored report per run) and show them on the operations view | pydantic-evals, Langfuse | "no stored eval results"; proves intelligence changes | low | no |
| 2 | **CI regression gate**: replay plus code checks on every change, no live-model calls | promptfoo | silent quality drops | medium | no |
| 3 | **Write-time keywords for each memory fact**, re-checked by redaction | A-mem | paraphrase recall (2/8), cheaply, no new store | low | yes: uses a model call per fact |
| 4 | **Hybrid recall**: pgvector plus the current lexical score, fused | mem0, Graphiti | paraphrase recall properly | medium | yes: embedding spend and a migration |
| 5 | **Validity windows on facts** (valid from / to, expiry for situational facts) | Graphiti, Supermemory | stale facts reaching the model | low | migration |
| 6 | **One forget across every store**, with a cascade test | Cognee, MemOS | erasure stays complete as stores grow | low | no |
| 7 | **Per-rule failure action** in the linter (block, rewrite or hand off), and tool-call checks before a quote or document is sent | Guardrails AI, NeMo, OpenAI Agents SDK | clearer, auditable gates | low to medium | no |
| 8 | **Per-turn relevant-rule selection**, so only the rules that apply go into the prompt (the linter still checks all) | Parlant | prompt size and cost (prompts are about 80,000 characters) | medium | no |
| 9 | **Conversation tests with a simulated user and an LLM judge** on a small sample | LiveKit Agents, DeepEval | real-model quality, measured | medium | yes: paid model calls |
| 10 | **Reviewer routing by availability and load** for quotes and documents | Chatwoot | slow approvals | low | no |

Later, after 1 and 2 exist: prompt optimisation (DSPy) and a voice pipeline (Pipecat, LiveKit).

## 4. Owner decisions still open
1. Embeddings and model calls for memory (recommendations 3 and 4).
2. Product fact sheets for Order Confirmation, Multi-Store Manager and Ops Hub.
3. A default country for local phone numbers.
4. A small paid real-model sweep (recommendation 9), with a spend limit.
5. Whether to push the brain-tab motion branch after the badge-wrap fix.
