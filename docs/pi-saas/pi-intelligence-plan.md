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

## 7. Round 2 (2026-11-30): the room conversation (evidence: production room 4f88b38a)

Evidence from a production room (48 transcript lines): the owner described a clothes shop in Lahore,
WhatsApp and Shopify orders, late replies at night, 11 staff, no one online at night, then asked
clearly which system to build and which features to keep. pi asked "how many staff" three times and
"how do orders come" twice, asked "did I understand correctly?" over and over, gave one vague idea and
went back to questions, and built problems on garbled speech-to-text ("followers mein kami", "purity ki
jaanch"). The speech-to-text script retry is fixed elsewhere (`room_speech.hear`, not touched here).

### 7.1 Why it happened (read in the code)

* `voice.asks_for_solution` was a short regex ("solution", "can you build"): "kaun sa system banaun",
  "features batao", "which system should I build" did not match, so the owner's request was treated as
  more intake and pi kept asking.
* The idea path gave ONE idea per request and capped a whole call at 2 ideas (`IDEA_CAP`); the spec's
  cap is 2 per problem, up to 8 per business (Book 5, decision 5).
* The ideas were checked only against G1 and G2 (`idea_filter.failures(text, owner)` with no context),
  not G7 (repeats and rejected ideas) or G8 (on the owner's problem map).
* "Never ask what they told you" was only a prompt sentence plus `asks_known` (word overlap with the
  conversation) and `_repeats` (exact text): a paraphrase, another language, or a slot filled three turns
  earlier got through, and nothing limited "did I understand?".
* The model's `learned` note went into the call's facts without any check against the owner's words.

### 7.2 What was built (branch `pi/intelligence`, all behind `response_rules.brain.meeting_room_smart`, default off)

* `pi_meetings/room_ledger.py` (pure): a ledger of slots (business, place, team, channels, pain,
  frequency, cost, tried, goal) filled from the owner's own words (English, Roman Urdu, Urdu script) and
  from what pi noted; the questions pi asked; `blocks(reply)` returns `repeat_question`,
  `asked_before:<slot>`, `slot_known:<slot>` or `confirm_cap` (one "did I understand?" per four pi turns);
  `low_confidence(text)` (script nobody here writes, a word repeated); `fact_grounded(fact, sources)`
  (figures must appear in the owner's words; plain English facts also need most content words; Roman
  Urdu and Urdu sources are compared by figures only); `asks_solution(text)` (the chat's own
  detectors `solution_ask.asked_for_ideas/asked_howto/asked_which_app` plus room phrasings);
  `allowance()` (2 ideas per problem raised, at most 8 per call).
* `voice.reply_to(ledger=, unclear=)`: a solution request is answered with up to 2 ideas from one
  structured call (`IdeaSet`), each through the spoken rules, the reply linter and the idea filter with a
  context built from this call (given, rejected, problems raised as map nodes, team size as resources),
  duplicates between the two dropped, none left means the fixed honest line. A blocked question gets one
  model retry that names what is known and what is still unknown; if it is blocked again the statement is
  kept and pi asks ONE fixed question about the first unknown slot it has not asked, then "anything else"
  once, then nothing. An unclear owner line is never built on: the model is told to ask for it again and
  its `learned` is dropped.
* `room_speech`: the ledger lives in the call session; an owner line fills it first (garbled fills
  nothing); the model's `learned` is dropped when it is not grounded; ideas count per idea.
* Flag plumbing: `meeting_room_smart` in `pi/policy.py`, `Orders.smart`, `Settings.smart`.
* Tests: `tests/unit/test_pi_room_ledger.py` (33) and `tests/unit/test_pi_room_golden.py` (17 scenarios:
  the production room, confirmation cap and a row that fails without the guard, solution request in
  English and in Roman Urdu with Urdu-script ideas, idea cap and the 8 ceiling, garbled line, price ask,
  card number, "are you human", price objection, silence, Urdu script intake, flag off unchanged).

### 7.3 Spec constraints checked and kept

* Free ideas only when the owner asks, what and why, never how-to, never a promised result, through the
  filter; no price, no card or ID, one question and it is last, AI disclosure first: all still enforced by
  `voice.allowed`, `constitution.lint` and the idea filter, and asserted by every golden scenario.
* NOT built, needs the owner (see section 8): the box offer in the room. In chat it is made once under
  R1-R3 or B1-B7 and an explicit "yes" goes through `decisions.py` with a reviewer; the room has no
  problem records, no S5 state and no yes gate, so building an offer here would bypass those gates. The
  room keeps its existing honest closing line (a person from the team goes through the options).

### 7.4 Modern techniques: what is in, what is not

* In: structured output with schema validation (`IdeaSet`, existing `ModelReply`); a best-of-N step that
  is checked by code, not by another model (ask for two ideas, keep each that passes every filter);
  a reflect step that is code-triggered (`ledger.blocks` sends one corrective note and re-asks).
* Not built (no live measurement possible here): routing idea turns to a stronger alias (the AI alias
  registry has `fast`); a model-based claim verifier for restated problems; embedding-based paraphrase
  detection (the slot classifier is regex plus `pi.slots.same_question`).

### 7.5 Real-model run (not done; estimate only)

17 golden scenarios, about 5 owner turns each, 2 to 3 model calls per turn (reply, correction, ideas)
is roughly 250 calls on the `fast` alias; with a stronger judge reading each transcript (17 calls of
about 3k tokens) the whole run is likely cents to one or two dollars at mini-class prices and a few
dollars with a frontier judge. These are estimates, not measurements. Ask the owner first (balance
auto-reload); the useful output is: repeated-question rate, "did I understand" per call, turns from the
solution request to the first idea (target: the same turn), share of ideas the filter drops.

### 7.6 Unverified live

Slot detection on real Urdu speech; whether `idea_filter` G8 (relevance on the problems raised) drops
too many room ideas (then pi says the fixed line, the old behaviour); whether the model writes ideas in
Urdu script when the owner mixes languages; the `asked_before` rule (never the same slot twice) may leave
pi silent when an answer was garbled and only the "ask again" note remains; grounding compares figures
and English words only.

## 8. Questions for the owner (round 2)

1. Room offer: may pi, after giving its ideas, say once that a person from the team can prepare them as a
   written proposal, and treat a clear "yes" as a request to the team (no box, no price)? That is lighter
   than the chat's box offer and needs your decision because the spec ties the offer to R1-R3/B1-B7.
2. May `meeting_room_smart` be switched on for the Workzap workspace for one test room, after this
   branch is merged and deployed?
3. Is "never the same slot question twice in a call" too strict when the owner's answer was garbled? The
   alternative is one repeat after an unclear line.
4. Ideas per problem: the room counts a problem by the pain lines the owner said (up to 8 kept). Is that
   close enough to the chat's problem records, or should the room create records (needs a migration-free
   store first)?

## 9. Round 3 (2026-11-30): lead mode, fewer questions, pi decides (flag `meeting_room_lead`)

Owner instruction: pi asks too many questions; it should decide for itself, keep the conversation moving
from its own side, ask fewer questions and still be a better partner. CLAUDE.md says one question per
message and last sentence; it does not say every message must ask. So zero questions is a valid message.

### 9.1 What changed (default off; flag off keeps the old behaviour unchanged)

* Flag `response_rules.brain.meeting_room_lead` (validated in `pi/policy.py`, plumbed `Orders.lead` ->
  `Settings.lead`). Lead uses the call ledger even when `meeting_room_smart` is off.
* Question budget in code (`Ledger.question_allowed`): a question is allowed only when a needed slot
  (business, pain, team, channels) is really unknown AND the last pi turn was not a question; the first
  two pi turns may each ask. When the budget says no, the question policy is "none" for that turn, the
  model is told so, and a question that still arrives is cut: the statement before it is kept, and when
  that is under three words a decision or next step is added.
* Forward moves in code: a bounded set of fixed decisions and next steps in pi's own voice (English and
  Urdu script, six each; they say what pi will do about the conversation, never a promise to the owner or
  team, never a fact the owner did not say). A bare question after the opening gets one prepended. When
  the model has nothing new, a forward line replaces the silence.
* Pi decides: once business, a problem and (team or channels) are known (`Ledger.ready`), the model is told
  `picture_complete` once: say what it understood in one or two sentences, name the first problem, and say
  the owner can ask for ideas whenever they like, with no question. Ideas themselves still come only on the
  owner's request, through the filter and the caps (section 7). Assumptions are to be labelled once in the
  prompt; there is no code check for that yet.
* `pi_meetings/room_metrics.py`: offline metrics for any call (scripted, recorded or real): question rate per
  pi turn, longest run of question turns, forward-move rate, repeated questions; `skip` leaves out the
  opening turns.
* Tests: `tests/unit/test_pi_room_lead.py` (12). The golden `Call` takes `lead=`.

### 9.2 Offline numbers (the replayed production call, 8 owner turns, scripted models; not live)

| Model | Mode | questions per pi turn | longest question run | forward-move rate | repeated questions |
|---|---|---|---|---|---|
| stubborn (asks every turn) | old | 1.00 | 8 | 0.12 | 2 |
| stubborn | smart | 1.00 | 7 | 0.14 | 0 |
| stubborn | lead | 0.25 | 2 (the opening) | 0.75 (1.00 after the opening) | 0 |
| obedient (follows the lead note) | old | 0.25 | 1 | 1.00 | 0 |
| obedient | lead | 0.12 | 1 | 1.00 | 0 |

"Stubborn" is a model that asks every turn whatever it is told, as in the live room; the lead numbers
are what the CODE enforces. The wording when a real model follows the lead note is not measured.

### 9.3 Spec check

* Kept: AI disclosure first, no price, no card or ID, one question and last sentence when one is asked,
  ideas only on the owner's request, through G1-G8 and the caps (2 per problem, 8 per call).
* Not volunteering ideas: the spec ties free ideas to an owner request, so pi only says the owner can ask.
  If the owner wants pi to offer ideas on its own once the picture is complete, that deviates from the
  spec and needs the owner's decision (question 5).
* The forward lines are statements about pi's own process. "I'll send these points to the team" and
  similar promises are NOT used; see question 6.

### 9.4 Real-model comparison run (not done; estimate only)

Same 17 golden scenarios plus this replay, each run three times (old, smart, lead) on the `fast` alias:
about 3 x 18 x 5 turns x 2-3 calls is roughly 800 calls; at mini-class prices cents to a couple of
dollars, a few dollars more with a judge for "does each turn move forward". An estimate, not a
measurement; ask the owner first. Report: question rate, longest question run, forward-move rate and
the share of lead turns where the model ignored the budget (the code cut the question).

### 9.5 Only a live room can confirm

Whether lead feels natural in Urdu and Roman Urdu; whether the fixed forward lines sound repetitive over
a 20-turn call (six per language); whether pi feels quiet once all needed slots are known (no questions
after that by design); whether the "pi decides" summaries are accurate on real speech.

## 10. Questions for the owner (round 3)

5. May pi volunteer one or two ideas by itself once the picture is complete (without being asked)? The
   spec says free ideas follow an owner request; this would be a deviation to approve.
6. May pi say, without asking, that the team will go through its notes (a statement of the plan, e.g.
   "the team will see these points"), or is any such sentence a promise to avoid?
7. Are six fixed forward lines per language enough, or should pi write its own decision lines under the
   same rules (a model call, checked like an idea)?
8. Should the needed slots (business, pain, team, channels) change per agent persona or industry?
