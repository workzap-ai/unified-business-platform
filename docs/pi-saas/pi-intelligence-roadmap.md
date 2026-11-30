# pi intelligence roadmap (enterprise): what makes pi measurably smarter

Branch `pi/intelligence-roadmap`, written 2026-11-30. It goes beyond two earlier documents and does not
repeat them: `pi-intelligence-plan.md` (jobs inventory, grounding, room ledger; branch `pi/intelligence`)
and `pi-human-voice-plan.md` (voice, memory; branch `pi/human-voice`). The pi Brain spec and the
non-negotiables in `CLAUDE.md` win over everything here; every conflict is a question in section 9.
Research is cited. Most sources are preprints, vendor blogs or trade press, flagged where it matters;
benchmark numbers are self-reported at the authors' operating points and are directional only.

## 0. Khulasa (Roman Urdu) / Summary

**Roman Urdu.** Pi ko "zyada intelligent" banane ke liye sab se pehle usay *napna* hoga. Hamare paas
learning, grader, canary, drift, release gate aur evalkit pehle se hain (yani kaafi kuch bana hua hai),
magar teen cheezein kam hain jo live galtiyon ki asal wajah thin: (1) Urdu/Roman Urdu speech-to-text
ka apna benchmark nahi (live mein Urdu Hindi aur Russian letters mein likhi gayi), (2) har jawab ka
asli kharcha aur "kitne masle hal hue" napne ka tareeqa nahi (price table mein pi ke main models hi
nahi), (3) judge (grader) ki position-bias aur insani agreement ki jaanch sirf relevance ke liye hai.
Smart banane ke tareeqe jo research se mile: sirf mushkil mod par bada model aur baqi par chhota
(cascade), sirf ahem outputs par alag model se verification, hybrid retrieval + reranking, aur
chhoti sachchi evaluation. Multi-agent se bachein: 3-10 guna zyada tokens aur aksar farq nahi.
Pehle 30 din napna, phir 60 din cascade aur verification, phir 90 din learning ko ek workspace par
canary ke saath on karna.

**English.** To make pi smarter we first have to measure it. The repo already has learning, grader,
canary, drift, a release gate and an evalkit, so the foundation is stronger than usual. Three gaps
caused the live failures: no own benchmark for Urdu/Roman Urdu speech-to-text, no unit economics (the
price table has no entry for pi's main models, so cost per conversation reads as zero), and judge
calibration exists only for the relevance samples. Levers with evidence: a cheap-first cascade, an
independent verifier on high-stakes outputs only, hybrid retrieval with reranking, and honest
outcome metrics. Do not add multi-agent. Order: measure (30 days), route and verify (60), then learn
online on one workspace behind the canary (90).

## 1. Research findings (what makes agents smarter in 2026)

1. **Independent verification is the loop that matters, and it is not free.** A July 2026 preprint on a
   production enterprise agent reports a planner-mediated check lifting GAIA validation (n=165) from about
   60% to 75.2%, with structure and routing steps also contributing; it argues the *independence* of the
   observer carries the effect ([Where Does Agent Reliability Come From?](https://arxiv.org/html/2607.17044v1)).
   Preprint, one benchmark, loop share not isolated.
2. **Reflection can hurt.** An agent-planning benchmark finds refinement helps holistic planning but
   short-horizon step decisions suffer over-correction ([arXiv 2606.04874](https://arxiv.org/html/2606.04874v1)).
   A practitioner guide puts a three-pass loop at 2-3x the cost and suggests capping at two or three
   passes ([Taskade](https://www.taskade.com/blog/self-improving-ai-agents-reflection), a blog: rule of thumb).
3. **Cascades and routers cut cost at a fixed quality bar.** FrugalGPT reports 50-98% savings to match the
   best single model ([arXiv 2305.05176](https://arxiv.org/pdf/2305.05176)); RouteLLM reports over 2x saving
   and about 95% of GPT-4 on MT-Bench with 26% of queries routed to the big model
   ([RouteLLM](https://sky.cs.berkeley.edu/project/routellm/), via a secondary write-up). Self-reported at
   chosen operating points; benchmark on our own turns before trusting any number.
4. **Hybrid retrieval plus reranking is the safe baseline; "agentic RAG" is unproven.** A 2026 financial QA
   benchmark found BM25 beating a dense retriever and the best system combining hybrid retrieval with neural
   reranking ([arXiv 2601.07711](https://www.arxiv.org/pdf/2601.07711) compares agentic and enhanced RAG; I could
   not see its headline numbers). A May 2026 paper found a lexical-only agentic system level with a hybrid one
   (0.717 vs 0.716) and cheaper ([arXiv 2605.27123](https://arxiv.org/pdf/2605.27123)).
5. **Structured output guarantees format, not truth.** One article reports constrained decoding at 91.37%
   against 93.63% unconstrained on function calling and a 3-9 point drop on open-weight models
   ([TDS](https://towardsdatascience.com/your-json-is-valid-but-your-data-is-wrong-five-failure-modes-llm-structured-outputs-wont-catch/),
   a blog). Self-consistency helps reasoning and short answers; for structured outputs the useful form is
   to validate the schema first, then vote on semantic equivalence
   ([arXiv 2602.00611](https://arxiv.org/pdf/2602.00611); I did not check its extraction numbers).
6. **LLM judges need calibration.** Rubric judges show position bias; shuffling rubric order and averaging
   permutations raised judge-human correlation ([arXiv 2602.02219](https://arxiv.org/html/2602.02219));
   exact-match agreement overstates quality without chance correction, so report kappa and the position flip
   rate ([MLflow guide](https://mlflow.org/articles/llm-judge-calibration/);
   [ACL Findings EMNLP 2026](https://aclanthology.org/2026.findings-emnlp.1444.pdf)). Judges also label
   "positive" more often than humans. Nothing here is specific to support agents.
7. **Learning from live traffic works when versioned, gated and reversible.** Agent-in-the-loop preference
   data shortened update cycles from months to weeks with a virtual judge plus sampled human checks
   ([arXiv 2510.06674](https://arxiv.org/html/2510.06674v1)); implicit dissatisfaction signals can act as
   preference data ([DRIFT](https://arxiv.org/pdf/2510.02341)); knowledge is promoted only as versioned,
   evaluated artifacts with rollback ([LinkedIn, arXiv 2608.10224](https://arxiv.org/pdf/2608.10224)); small
   canary share (5-10%) watched 24-48 hours ([arXiv 2601.22025](https://arxiv.org/pdf/2601.22025)).
   More data can hurt once accuracy is high ([arXiv 2604.09791](https://arxiv.org/pdf/2604.09791)).
8. **Multi-agent is usually the wrong first step.** Anthropic reports 3-10x more tokens than a single agent
   and says better prompting of one agent often matched elaborate multi-agent designs; use it for context
   pollution, parallel work or specialised tool selection. Routing customer queries to different prompts and
   tools is a workflow, not multiple agents
   ([Building effective agents](https://anthropic.com/engineering/building-effective-agents),
   [multi-agent article](https://claude.com/blog/building-multi-agent-systems-when-and-how-to-use-them)).
9. **Approval must be tiered and enforced outside the prompt.** Approval only where human judgment changes
   the outcome; fail closed on unknown tools; show the exact action, payload and blast radius; a prompt is
   not an enforcement mechanism; classifier-only gates are weak
   ([AWS agentic lens](https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentsec04-bp02.html),
   [OWASP AI Agent Security Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/AI_Agent_Security_Cheat_Sheet.html)).
   An EU AI Act oversight date quoted by one vendor (2 December 2027) is secondhand: verify before use.
10. **Urdu speech is a known weak spot, and code-switching is worse.** Whisper-large performed best on
    conversational Urdu in one benchmark ([WER We Stand](https://arxiv.org/html/2409.11252v3)); another study
    reports Whisper-large-v3 WER 0.289 without code-switching and 0.532 with it, and that it transliterated or
    translated English into Urdu script instead of keeping the words
    ([arXiv 2605.17846](https://arxiv.org/pdf/2605.17846), as summarised by the search tool; check the paper).
    No benchmark of Roman Urdu code-switching for LLMs was found.
11. **Honest unit metrics.** Containment rewards deflection; resolution rate plus cost *per resolution* is the
    honest number (example: $5 per contact but about $7 per resolution), with re-contact and error rate as
    quality checks ([Voiceflow](https://www.voiceflow.com/blog/customer-service-metrics),
    [Zendesk](https://www.zendesk.com/blog/ai/productivity/ai-resolution-rate/),
    [Ada](https://www.ada.cx/blog/why-customer-service-leaders-are-sounding-the-alarm-on-containment-rate/);
    vendor sources). No source covered CSAT proxies at low survey coverage.
12. **Market context (vendor/trade press, indicative only).** WhatsApp is a main sales channel for many
    Pakistani micro and small businesses and payments are mostly manual (bank, wallets); one report says Meta's
    business-message prices for Pakistan rise sharply from 1 October 2026
    ([ProPakistani](https://propakistani.pk/2026/09/15/meta-charges-pakistan-11x-more-than-india-for-whatsapp-business-messages/),
    [ChatDaddy](https://chatdaddy.tech/blog/whatsapp-marketing-pakistan)). User counts conflict (82M vs 100M+). Verify
    against Meta's own documents before it drives pricing.

## 2. Audit: what the repo already has (read in code, not guessed)

| Area | Exists | Evidence |
|---|---|---|
| Learning loop | scoring by outcome (no sales reward), example bank, lessons with risk tiers, question arms (Thompson), nightly run, canary, drift monitor, release gate; opt-in, frozen unless `learning_frozen` is exactly false | `pi/learning*.py`, `experience_scorer.py`, `scripts/pi_release_gate.py` |
| Evaluation | evalkit (cases, split, scorers, replay), two-reviewer human labelling with kappa, relevance calibration, `pi_room_eval.py` (`--real` needs `--yes-spend` and a call cap), expert-vs-free eval | `pi/evalkit/*`, `scripts/pi_*_eval.py` |
| Idea engine | expert advisor (3 stages), idea filter G1-G8, retrieval by problem and goal (not words) | `expert_advisor.py`, `idea_retrieval.py` |
| Tools | controlled tools for Shopify order status, calendar booking, confirmation email, with the verified customer taken from the CRM record, never from model arguments | `pi/tools/connector_handlers.py` |
| Model access | aliases (`pi_brain` = gpt-5.4-mini, `stt_live` = gpt-4o-transcribe, etc.), failover, usage events | `ai/registry.py` |

What is missing or weak (each verified by reading the file):

1. **Prices are missing for the models pi uses most.** `DEFAULT_PRICES` lists only gpt-4o-mini, the embedding
   model, two Gemini and two Groq models, and says "UNVERIFIED". `gpt-5.4-mini` (pi_brain), `gpt-4o-transcribe`,
   `whisper-1` and `gpt-4o-mini-tts` have no price, so cost per conversation cannot be computed. (Settings can
   override with `AI_MODEL_PRICES`; whether production sets it was not checked.)
2. **No resolution or cost-per-resolution metric.** `solution_metrics.py` is read-only and deliberately has no
   offer-acceptance metric (spec 3.2). There is no defined "resolved" and no unit-cost view.
3. **Judge calibration covers relevance only.** Kappa and human labelling exist for relevance samples; the
   learning grader has no position-flip test and no permutation averaging.
4. **No Urdu/Roman Urdu speech-to-text benchmark on our own audio.** The live rooms showed Urdu written in
   Hindi and Russian letters; a guard now retries as Urdu (`room_speech.wrong_script`, commit d7cdbb94) but
   nobody measures word error rate per model and per language setting.
5. **No per-turn model routing.** One alias per job; there is no "cheap first, escalate on doubt" path. A grep
   for a reasoning-effort parameter found it only on the Anthropic provider, not on the OpenAI path (the
   provider used for `pi_brain`); confirm against the provider's current API before relying on this.
6. **Wiring of customer-data tools into everyday conversation was not verified.** The tools exist and are
   scoped; how often the chat or room path calls them for an order or booking question was not checked.
7. **Retrieval is rule- and problem-keyed (good) but has no measured hybrid ranking.** `idea_retrieval.py`
   ranks by a structured key with words as a tiebreak; the example bank can use embeddings when a model is
   configured. No retrieval-quality metric (recall at k) was found.
8. **Verification of high-stakes outputs by an independent model is not in the design.** The room now has
   grounding of figures and a ledger (branch `pi/intelligence`), which are code checks, not a second reader.

## 3. Ranked roadmap (impact, effort, risk against the non-negotiables)

| # | Item | Impact | Effort | Risk | Measured by (offline first) |
|---|---|---|---|---|---|
| 1 | Unit economics: verified prices for every model in use, cost per conversation, per resolution | High: nothing else can be judged without it | S | None | cost per resolution on replayed conversations (`cost_per_resolution`) |
| 2 | Urdu/Roman Urdu STT benchmark: 40-60 consented clips, compare current model, language hints and a Whisper-large option; WER, CER, wrong-script rate | High: live failures started here | M | None offline; clips need consent and redaction | `wer`, `cer`, `wrong_script_rate` per setting |
| 3 | Judge calibration for the learning grader: position flip rate, permutation averaging, kappa against two human reviewers | High: protects the whole learning loop | S | None | flip rate under 10% (target is a proposal), kappa reported with n |
| 4 | Cheap-first cascade for non-sensitive turns (acknowledge, restate, clarify); big model only for diagnosis, ideas, documents | Medium-high: cost and latency | M | Low: rules stay in code (linter, gates) whatever model writes | quality parity on golden set at fixed bar; cost per resolution |
| 5 | Independent verifier (different model, max 2 passes) on summaries, proposals and quote text only | Medium-high | M | Low: never on live chat turns (over-correction, cost) | unsupported-claim rate on golden meetings |
| 6 | Hybrid retrieval (BM25 + embeddings + rerank) for Knowledge and the example bank, with a recall-at-k set | Medium | M | Low | recall at 5 on labelled queries |
| 7 | Close the customer-data loop: confirm the order/booking tools are reachable from chat and room, add golden cases for "where is my order" | Medium | S-M | Low (tools already scoped) | tool-call success on golden |
| 8 | Outcome-based learning online for one workspace: staff overrides and edits become reviewed lesson proposals; implicit dissatisfaction signals (re-ask, repeat, "nahi") as a guardrail, not a reward | Medium-high over time | L | Medium: needs the canary and freeze rules unchanged | guardrails flat, reward up at canary |
| 9 | HITL hardening: show the exact action and payload to the reviewer, fail closed for any tool not marked low-risk | Medium | S | None | red-team: unknown tool is refused |
| 10 | Do not build multi-agent. Keep one agent with routing | n/a | none | n/a | token cost per resolved conversation stays flat |

## 4. What not to do

* No learned content ever overrides a rule; learning stays frozen unless the workspace owner sets it.
* Do not reward offers, quotes or payments (spec 8.3 already forbids it); outcome metrics are resolution
  quality, repeat contact and handoff quality, never sales conversion.
* Do not add reflection loops to live voice turns: latency, cost and over-correction risk.
* Do not trust any benchmark number above without running it on pi's own transcripts.

## 5. Offline enablers added in this branch

`app/modules/pi/evalkit/enablers.py`, tested by `tests/unit/test_pi_evalkit_enablers.py` (6 tests): `wer`,
`cer` and `wrong_script_rate` for speech-to-text, `position_flip_rate` for judges, and
`cost_per_resolution`. They make no model call and touch no database. They are the measuring sticks for
items 1-3; nothing else in the product imports them yet.

## 6. 30 / 60 / 90 days

* **Days 1-30, measure.** Items 1, 2, 3 and 9. Owner verifies prices for the models in use. Collect and redact
  the clips. Output: a baseline table (cost per resolution, WER per setting, judge flip rate and kappa).
* **Days 31-60, route and verify.** Items 4, 5, 6, 7 behind flags, each accepted only if golden quality holds
  at the same bar and cost per resolution does not rise. The room smart flag (`meeting_room_smart`) is
  evaluated here in one test room.
* **Days 61-90, learn.** Item 8 on one workspace with the canary and release gate as they are, drift watched
  weekly; roll back at the first guardrail rise.

## 7. Cost model (estimates, not measurements)

Per conversation: `cost = sum over calls of (input tokens x input price + output tokens x output price)`
plus speech-to-text and text-to-speech minutes. Prices for pi's models are not in the repo and not verified
here, so no dollar figure is given for them. For the offline work only:

* Item 2 (STT benchmark): about 50 clips x 2-4 settings = 100-200 transcription calls of under a minute each.
* Item 3 (judge calibration): 100 pairs x 2 orders x about 3 permutations = about 600 judge calls on the
  mini model.
* Item 5: at most 2 extra model calls per document, only for documents.
Approve a cap before any real run; the existing `--yes-spend` and `--max-calls` convention applies.

## 8. Not verified

* All benchmark numbers (section 1) are the authors' own and from other domains; none were reproduced on pi.
* Whether production sets `AI_MODEL_PRICES`; whether tools are called from chat and room.
* Roman Urdu behaviour: no benchmark exists, ours would be the first.
* The OpenAI path's reasoning controls were inferred from a grep, not from the provider's documentation.
* No real model was called in this work; no spend.

## 9. Questions for the owner

1. Which prices are correct for `gpt-5.4-mini`, `gpt-4o-transcribe`, `whisper-1` and the speech model? Without
   them item 1 stays blind. (The earlier human-voice plan also notes `gpt-4o-mini-tts` is listed as deprecated
   on 2027-01-06: please confirm on OpenAI's page.)
2. May I collect 40-60 short consented clips from your own rooms for the STT benchmark? Who consents?
3. A cascade lets a small model write routine turns while code keeps the rules. Is that acceptable for the
   spoken room path, or must pi's brain model write every spoken turn (spec wording)?
4. Does the spec allow a second model to read a summary or proposal before a reviewer sees it (item 5)?
5. Who are the two human reviewers for judge calibration (the process needs two named people and a third
   adjudicator)?
6. Which workspace may run item 8 first, and who watches the weekly drift report?
7. Open conflicts carried from earlier plans, still unanswered: blueprint cost versus "pi never prices", and
   options comparison versus the 2 plus 2 free-idea cap.
