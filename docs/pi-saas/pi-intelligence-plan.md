# pi intelligence plan: reasoning quality, job coverage, tools, evaluation

Status: PROPOSAL plus one small implemented change (branch `pi/intelligence`), 2026-11-30. Nothing
here is real-model verified. Lane: reasoning, grounding, tools, evaluation. Voice timing, TTS style,
memory ranking and the room UI belong to the other two sessions (`pi/human-voice`, `pi/room-ux`).
The non-negotiables in CLAUDE.md and the pi-brain-v3 specification win over everything below; where
an idea touches one, it is listed under "Questions for the owner" and not built.

How this was made: code read in this session for the meeting jobs (`pi_meetings/qa.py`,
`insight_rules.py`, `analyse.py`, `voice.py`, `room_turns.py`, `room_speech.py`), the existing plans
`pi-core-intelligence-coverage.md` and `pi-existing-failures.md` (headings only), the repo memory notes,
and six web searches. The WhatsApp brain-mode code was NOT re-read for this plan; its row below
repeats the existing docs and is marked as such.

## 1. Inventory of pi's jobs

| Job | What it does today | Gates enforced in code | Known weak spot |
|---|---|---|---|
| WhatsApp conversation (brain mode) | 22-state machine, problem notes, offer and decision gates, documents, learning (opt-in) | linter, state guards, decision gates, safety pre-model gates | per existing docs: no runtime pre-presentation self-check (Q-9), no contradiction check (Q-7), execution not in roadmap (Q-8); not re-verified here |
| Meeting attendee, own rooms | speaks only when named or in intake mode; AI disclosure first; turn manager `room_turns.decide`; spoken-reply gate `voice.py` | `voice.allowed`, `constitution.lint`, price/forbidden-ask/digit filters | found live today: name misheard ("Pai", "bye"), barge-in cut the disclosure (both fixed on main / pending push) |
| Meeting attendee, Zoom/Meet/Teams (Recall) | listen-only transcript | redaction | none new |
| Meeting analysis | summary, actions, problems, decisions as insights; `insight_rules.validate` keeps only sourced items | stated needs a real cited segment; owner a role only; no price in an AI conclusion; dedupe | a "stated" insight may carry a figure the cited words never contain (fixed behind a flag, section 5) |
| Meeting Q&A | `qa.ask`: model sees transcript lines, must cite lines; no cited line means "not said" | citation exists, redaction, role wording | citation proves a line exists, not that the answer repeats its figures (fixed behind a flag) |
| Room copilot, live captions, chapters, "pi presents" | tips to staff, translated captions, key moments, slides | code filters PRICE / FORBIDDEN_ASK / MONEY / DIGITS / EMAIL on tips | no claim-level check of tips against the transcript (plan item 4) |
| Documents, quotes, proposals | reviewer approves every solution document and quote; pi never prices | approval gate | Q-4 options comparison and Q-5 blueprint schema are proposals only |
| Follow-ups and reminders | `brain_followups.py` (documents, paused, kickoff) | opt-in flags | no measured effect on reply rate |
| Customer portal, pi Assistant, Nori board/support | role-scoped figures, setup help, board forward; Nori support mode built OFF | role scoping | not assessed here |
| Agents and personas | meeting agents with voices and characters | persona is data below the rules | no per-agent evaluation |

## 2. Research findings (cited; most sources are vendor blogs, flagged where so)

1. **Grounding is claim-level, not link-level.** A citation can point to a real passage that does not
   say what the answer says. Practitioners decompose an answer into claims and verify each claim
   against its specific cited span, and track citation precision and recall
   ([eTracer, claim-level grounding](https://arxiv.org/html/2601.03669),
   [3-layer citation check, blog](https://dev.to/yaseen_tech/why-your-ai-cites-real-sources-that-never-said-that-and-the-3-layer-fix-1hf4),
   [Dataiku, grounding verification](https://www.dataiku.com/blog/grounding-verification-in-ai)).
   One paper reports a 29 percent groundedness gain from inference-time citation enforcement
   ([ACL FinNLP 2026](https://aclanthology.org/2026.fnp-1.4.pdf)); the snippet was truncated, so treat
   the number as unverified. Full claim verification with a model is costly
   ([arXiv 2603.17872](https://arxiv.org/html/2603.17872)); cheap code checks come first.
2. **Most hallucination is retrieval gaps and noisy context**, so fix retrieval before blaming the model
   ([Splunk guide](https://www.splunk.com/en_us/blog/artificial-intelligence/rag-hallucination-reduction.html), vendor).
3. **Retrieval: hybrid lexical plus vector, then rerank.** BM25 plus dense with reciprocal-rank fusion,
   100 candidates then a cross-encoder to 5; a reranker cannot recover a chunk that never reached the
   candidate set, so first-stage recall matters ([hybrid pipeline study](https://arxiv.org/pdf/2511.22240),
   [LINE conversation retrieval](https://arxiv.org/pdf/2608.27809),
   [budgeted agentic search](https://arxiv.org/pdf/2603.08877)). Meeting-transcript specific benchmarks
   were not found; chunk size matters and is workload dependent.
4. **Evaluation.** Validate an LLM judge against your own rubric before relying on it; known biases are
   position, verbosity and self-preference; a tool-using judge is not immune
   ([LLM-as-judge survey](https://arxiv.org/pdf/2411.15594), [bias study](https://arxiv.org/pdf/2410.02736),
   [agent-as-judge confirmation bias](https://arxiv.org/pdf/2611.05662)). Golden sets go stale; add each
   production miss as a new case with why it failed; wire the offline tier into CI as a gate
   ([eval guide](https://dev.to/aiarch_wibo/how-to-evaluate-an-llm-agent-evals-golden-sets-and-llm-as-judge-1e2g),
   [regression evals](https://dev.to/dishant_sethi/how-to-evaluate-llm-outputs-building-evals-that-actually-catch-regressions-511k)).
5. **Tool failures and approvals.** Classify errors (transient: retry with backoff and jitter;
   model-recoverable: return to the model; user-fixable: pause for a person); per-tool timeouts; cap
   retries (about three) then escalate; ordered fallbacks; approval steps as first-class states with
   timeouts and audit; idempotent tools before retry; step and cost budgets to stop loops
   ([AWS agentic lens](https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentops04-bp03.html),
   [LangChain fault tolerance](https://docs.langchain.com/oss/python/deepagents/fault-tolerance.md),
   [GuardianAgentBench](https://arxiv.org/pdf/2607.20982), control-flow patterns blog
   <https://dev.to/kunal_d6a8fea2309e1571ee7/ai-agent-control-flow-patterns-2026-retries-hitl-checkpoints-4lfg>).
6. **Intake and sales.** Layer frameworks: SPIN-style questions drive the conversation (situation,
   problem, implication, need-payoff), BANT-style fields as a cheap routing check, MEDDIC only for
   long multi-stakeholder deals; treat an objection as a discovery prompt ("what is behind that
   concern?"). Sources are vendor pages and quote unreliable statistics
   ([HubSpot](https://blog.hubspot.com/sales/discovery-call-questions),
   [Avoma](https://www.avoma.com/blog/discovery-call),
   [Highspot](https://www.highspot.com/blog/discovery-call-questions/)).
7. **Urdu and Roman Urdu.** Whisper had about 104 hours of Urdu in training; conversational speech and
   code-switching are the weak points; small models are much worse (33 to 67 percent WER without fine
   tuning). No independent Roman Urdu benchmark was found; the one measurement is a self-reported model
   card whose references were LLM-written ([Urdu ASR benchmark](https://arxiv.org/html/2409.11252v3),
   [lightweight Whisper](https://arxiv.org/pdf/2508.09865),
   [zero-shot Urdu NLP](https://arxiv.org/pdf/2405.15453v2.pdf),
   [model card, self-reported](https://huggingface.co/emads/whisper-large-v3-urdu-v2)). Consequence:
   every figure and name taken from speech needs a source check, and pi's own name is spelled many ways
   (this is what broke the live test today).
8. **Voice agents** (barge-in, endpointing, echo): covered by the human-voice session, not repeated here.

## 3. Gaps against the research, ranked (impact, then risk to the non-negotiables)

| # | Gap | Jobs | Risk to rules | Effort |
|---|---|---|---|---|
| 1 | Answers and "stated" insights can hold figures their cited lines never said (citation is link-level) | Q&A, analysis | none; only makes pi more careful | done behind a flag (section 5) |
| 2 | No claim-level check of summaries and tips against the transcript (needs a model or NLI) | analysis, copilot | none; costs tokens | M; needs the owner's cost yes |
| 3 | Retrieval for long meetings is keyword match plus neighbours; no fusion with embeddings, no rerank | Q&A | none | M; measure recall on golden questions first |
| 4 | No golden set and no regression gate for meeting Q&A and analysis | Q&A, analysis | none | S; 9 offline cases added, grow from live misses |
| 5 | Tool and provider failure handling is per-call retry; no classification (transient vs model vs person) or circuit state surfaced to the user | all model jobs | low | S to M |
| 6 | Runtime pre-presentation self-check for solution documents (existing Q-9) | documents | conflicts to resolve first | M |
| 7 | Contradiction check against the stored record (existing Q-7) | WhatsApp, memory | low | M |
| 8 | Intake question ranking: ask what changes the answer most (existing Q-2), SPIN-shaped | WhatsApp, rooms | one question last stays | M |
| 9 | Name and figure robustness for Urdu speech: variants table for pi's name; spoken-number joining exists | rooms | none | S, partly done (name) |

## 4. Measurement

* Offline, free, in CI: `tests/unit/test_pi_meeting_grounding.py` (golden figure cases, the Q&A gate
  with a scripted model, insight demotion). Add a row for each live miss.
* Metrics to start recording once the flag is on for a workspace: share of answers turned into "not
  said" by the check (too high means the check is too strict or transcripts hold number words),
  share of "stated" insights demoted, reviewer edit rate on insights.
* A real-model evaluation (judge or claim verification) is NOT run. Cost estimate if wanted: one
  25-question golden set over 5 transcripts of 10 to 15 minutes, answered by the "fast" alias and judged
  by one stronger model, is roughly 100 model calls and a few thousand tokens each; at gpt-4o-mini
  class prices that is cents, at a frontier judge perhaps one to three dollars. This is an estimate,
  not a measurement; ask the owner before running it (balance auto-reload).

## 5. Implemented in this branch

* `pi_meetings/grounding.py`: figure extraction (digits in any script, separators ignored) and
  `unsupported_figures`.
* `qa.ask(check_figures=...)`: an answer whose figure is not in its cited lines becomes "not said in
  this meeting".
* `insight_rules.validate(check_figures=...)`: a "stated" insight with an unbacked figure is demoted to
  "inferred", which already strips its owner and due date and rejects prices.
* Flag `response_rules.brain.meeting_ground_figures` (default off, validated in `pi/policy.py`), wired
  into `POST /pi/meeting-intel/{id}/ask`. The analysis worker path is NOT wired yet (needs the same
  flag read in `analyse.run`); the argument exists and defaults to off.
* Tests: `tests/unit/test_pi_meeting_grounding.py`.

Unverified: behaviour on real transcripts (number words, "5k" versus "5000" are treated as different
figures, so the check errs towards "not said"); effect on answer quality; the rate of false "not said".

## 6. Questions for the owner

1. May `meeting_ground_figures` be switched on for the Workzap workspace after a read-only dry run
   that only counts how many answers and insights it would change?
2. Claim-level verification of summaries with a second model call (gap 2): yes or no, and a monthly cap?
3. Existing conflicts still open: blueprint cost versus "pi never prices"; options comparison versus
   the 2 plus 2 free-idea cap (see `pi-core-intelligence-coverage.md`).
4. For intake questions (gap 8), is a SPIN-shaped ordering acceptable inside the one-question-last rule?
