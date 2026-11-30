# pi human voice and memory: research, gaps, plan

Status: research and audit 2026-11-30; one improvement implemented (default off). Everything here
sits below the non-negotiables in `CLAUDE.md`; where an idea touches the spec it is listed as a
question, not built.

## 1. What the research says (practical, not academic)

Sources are vendor and practitioner write-ups plus arXiv abstracts read through search snippets; none
of the numbers below were reproduced here. Treat them as direction.

| Topic | Finding | Source |
|---|---|---|
| Turn-taking | Silence timers alone give long pauses; newer systems predict the end of a turn from words and prosody. | [Stanford HAI](https://hai.stanford.edu/news/it-my-turn-yet-teaching-voice-assistant-when-speak), [Full-Duplex-Bench](https://arxiv.org/html/2503.04721v3) |
| Backchannels | "mm-hm" signals attention; false interruptions are most frequent in casual talk where backchannels are common. | [TurnBench](https://huggingface.co/papers/2608.25218.md), [backchannel prediction](https://arxiv.org/pdf/2410.15929) |
| Disfluency | Artificial fillers can raise perceived naturalness and manage turn-taking, at the cost of seeming less competent. | [disfluent agents](https://arxiv.org/pdf/2507.18315) |
| Barge-in | Cancel all in-flight output on a real interruption; do not let the agent hear itself. | [Picovoice failure modes](https://picovoice.ai/guide/voice-agents/common-failure-modes/), [barge-in logic](https://dev.to/vaiu-ai/how-to-build-reliable-barge-in-logic-for-voice-agents-k1a) |
| Reply shape | One to three short sentences, one question per turn. | [Vapi](https://docs.vapi.ai/prompting_guide), [LiveKit](https://docs.livekit.io/agents/start/prompting) |
| Misheard speech | A transcript is a guess: confirm only when it matters, ask to repeat once, never loop. | [tianpan.co](https://tianpan.co/blog/2026/05/18/voice-agent-trusts-every-transcription-error), [AssemblyAI](https://www.assemblyai.com/blog/why-your-voice-agent-mishears-8-as-h) |
| TTS style | `instructions` is free text (tone, pace, accent); several users report the newest snapshot follows it loosely. **The OpenAI guide lists `gpt-4o-mini-tts` as deprecated, shutting down 2027-01-06.** | [OpenAI TTS guide](https://developers.openai.com/api/docs/guides/text-to-speech), [forum](https://community.openai.com/t/tts-no-longer-follows-instructions-parameter/1371743) |
| Memory | Benchmarks test finding a buried fact, joining facts across sessions, time, preferring newer values and not mistaking a guess for a statement. | [LongMemEval](https://arxiv.org/html/2410.10813v2), [H-MEM](https://arxiv.org/pdf/2507.22925), [comparison](https://arxiv.org/pdf/2604.01707) |

Not found in search: reliable guidance on warmth/empathy wording, humour limits, Urdu/Roman Urdu naturalness
and silence re-prompt timing. Those need listening tests with real users, not a search.

## 2. Audit: what pi already does

- Reply shape and lead-the-conversation prompt: `voice.py` SYSTEM (1-2 short sentences, one question last, new fact only, no repeated opener, language kept). Matches the guides.
- Thinking sound, listener nods, "take your time" nudge, slow-down request, language switch: `room_speech.py`.
- Turn-taking rules (named, cooldown, reply gap, caps), name spellings: `room_turns.py`.
- Echo guard, energy turn cutter, barge-in with grace and a protected disclosure: `room_vad.py`, `room_speech.py`, `room_agent.py`.
- Memory: ranking by rare-word overlap, status and recency, dedupe, cap (`memory_rank.py`), earlier calls in priority order (`meeting_memory.py`), recall note in the prompt (`voice.MEMORY_NOTE`), bench in `tests/unit/pi_memory_bench.py`.

## 3. Gaps and ranked improvements

| # | Gap | Fix | Effort | Risk vs non-negotiables | Measured by |
|---|---|---|---|---|---|
| 1 | A clear turn that speech-to-text could not read is dropped silently; the person hears nothing. | Repair line, once, polite, after the AI disclosure, cap 2 per call. **Done, default off** (`ROOM_REPAIR=1`). | S | Fixed line, one question last, no price. | Unit test (off by default, disclosure first, once). Live: needs a real quiet-voice call. |
| 2 | `gpt-4o-mini-tts` is deprecated 2027-01-06. | Choose the replacement (Realtime API model named in the guide, or another TTS) and keep the `synthesize` interface. | M | Moving to a speech-to-speech model would speak before code can judge the words: do not; keep text-first. | Latency and accent listening test. **Owner decision.** |
| 3 | Energy-based voice detection writes sentences out of noise. | Neural VAD (Silero or WebRTC) behind a default-off flag. | M | None (input side only). | Recorded clips: false-start rate with and without. |
| 4 | Backchannel versus interruption is decided by duration only (0.6 s). | Classify by short text ("hmm", "ji") after the fact; do not cut on it. | M | None. | TurnBench-style scripted overlaps. |
| 5 | One TTS style for every line. | Pick style by situation (calm and slower after a problem was described, brisker for acknowledgements). Needs a signal; a keyword rule would be guesswork. | M | Style only. | Listening test. |
| 6 | Recall wording: `MEMORY_NOTE` forbids reading the file out but gives no model of a natural callback. | Add one example phrase ("you mentioned ...") for owner-stated facts only. | S | Must not become "I have a file on you". | Prompt test plus the memory bench. |
| 7 | No measure of warmth or naturalness. | A small rubric run by the `grader` agent on simulated calls. | M | Costs model calls: ask first. | Rubric scores before/after. |

## 4. Questions for the owner

1. Which text-to-speech replaces `gpt-4o-mini-tts` before 2027-01-06?
2. Is a short polite "could you say that again?" acceptable in rooms (item 1)? It is off until `ROOM_REPAIR=1` is set on the room agent; env changes need your word.
3. Humour, small talk and Urdu warmth wording: do you want a style guide written by someone who speaks Urdu natively, then encoded in the prompt?

## 5. What is not verified

All live-sound effects (naturalness, timing, accent) are unmeasured: no real audio was played here. The unit tests prove the rule, not the feel.

## 6. Second pass (2026-11-30): deeper memory and conversation research

Overlap check: `pi-intelligence-plan.md` (branch `pi/intelligence`) owns grounding, claim-level checks,
hybrid retrieval over transcripts, evaluation and tool failures. This section owns customer memory
(what is stored, ranked and said) and in-call conversation carry. Nothing here repeats its gaps 1-9.

### 6.1 Research, with sources (vendor blogs flagged; benchmark numbers conflict between papers and
were not reproduced)

- **Architectures.** Letta/MemGPT pages memory between context and storage and lets the agent edit its
  own blocks; Mem0 extracts and consolidates facts in user/session/agent scopes; Zep/Graphiti keeps a
  temporal graph where a changed fact is **invalidated, not deleted** (validity windows); A-Mem makes
  each interaction an atomic linked note but costs a model call per insertion
  ([comparison](https://dataaspirant.com/blog/mem0-vs-letta-vs-zep/), [InfraNodus](https://infranodus.com/docs/llm-memory-tools-comparison),
  [Atlan](https://atlan.com/know/best-ai-agent-memory-frameworks-2026/), [H-MEM](https://arxiv.org/pdf/2507.22925)).
  Reported LoCoMo scores differ by judge protocol and are not comparable
  ([Cognis](https://arxiv.org/pdf/2604.19771), [comparison paper](https://arxiv.org/pdf/2604.01707)).
- **What to store and when.** Typed memory (facts with source and time, preferences, commitments) beats an
  undifferentiated log ([Memanto](https://arxiv.org/pdf/2604.22085), [schema-grounded memory](https://arxiv.org/pdf/2604.27906)).
  Inferred follow-ups are best kept as **short-lived commitments**, separate from durable facts, shown to
  the user, dismissible and capped per day ([OpenClaw commitments](https://docs.openclaw.ai/concepts/commitments)).
- **Forgetting, privacy, consent.** Users expect task-relevant memory kept and stale or sensitive detail
  dropped, with an audit of why; most remembered items are added implicitly, and almost no work models
  "ask first" permission states ([Forgetful but Faithful](https://arxiv.org/pdf/2512.12856),
  [Before Bringing It Up](https://arxiv.org/pdf/2610.09470), [privacy-aware memory](https://arxiv.org/pdf/2608.16551),
  [ChatGPT memory audit](https://arxiv.org/pdf/2609.14697)).
- **Spoken memory across sessions**: [PERSIST](https://arxiv.org/pdf/2610.07725) (who-what-when memory for
  full-duplex spoken dialogue) is the closest to pi's room.
- **Not found:** research on how to phrase a recalled fact ("last time you mentioned ..."), on telling a
  welcome callback from an unwelcome one, and on pronoun/ellipsis resolution in spoken Roman Urdu
  (coreference work exists for Hindi text only: [CRAC 2024](https://aclanthology.org/2024.crac-1.7.pdf),
  [TransMuCoRes](https://arxiv.org/pdf/2402.13571), [code-switching survey](https://arxiv.org/html/2510.07037v1)).
  These are design choices for the owner and listening tests, not citations.

### 6.2 Audit of the real memory path (evidence from the offline bench)

Path: `context_memory.build_context` -> `known_records` -> `shared_memory.from_context/brief` (cap 1800,
40 records, ranked by `memory_rank.order`) -> room: `meeting_memory.load` (cap 3200, plus earlier calls) ->
`meeting_memory.speakable` (only owner-said/confirmed records) -> `voice.reply_to` with `MEMORY_NOTE`.

Weaknesses found, each reproduced by a bench case or a unit test:

1. **Open promises were not raised unless the message matched them.** A commitment made last call
   ("will send the product sheet by Friday") ranked below 60 unrelated notes when the person just said
   "good morning". `MEMORY_NOTE` asks pi to follow up once, but the record often never reached the prompt.
2. **Two values of one fact could collapse into one record.** The tokenizer dropped one-digit tokens, so
   "staff: 9" and "staff: 12" looked identical to the duplicate filter and the older value (or the newer) was
   silently deleted. This was a real bug in default behaviour, fixed regardless of any switch.
3. **No replaced marker.** Even when both values reached the model, nothing said which was current beyond
   a `when` date.
4. **Short follow-ups were searched alone.** "and how much does that cost" has no content word, so the memory
   about the loom they had just discussed did not rank.

### 6.3 Implemented (default off; switch `PI_MEMORY_V2=1` on the room agent, needs the owner's word)

- `memory_rank.order(..., loops=True)`: up to 3 stated promises/next steps/commitments (owner-said,
  confirmed or remembered; never a pi guess) are lifted, also when there is no query.
- `memory_rank.carry_query`: a thin message (<=3 content words, or <=5 with "that/it/wahi/uska") is searched
  together with the owner's line before it.
- `shared_memory._mark_replaced`: with `v2`, the older dated value of the same fact (same source and kind) gets
  `replaced: true`; nothing is dropped.
- Digit fix in `memory_rank.tokens` (default on): single digits are tokens.
- Wiring: `meeting_memory.speakable(v2=...)` and `voice.reply_to` (env switch). The WhatsApp chat path is NOT
  switched; `shared_memory.from_context(v2=...)` is available but unused there.

### 6.4 Bench result (no model, no database; `python tests/unit/pi_memory_bench.py [--v2]`)

| | cases passing | notes |
|---|---|---|
| Before this pass | 9/9 | the original nine cases |
| New cases added first (red), switch OFF | 9/12 | open-loop, supersede, coreference fail |
| Switch ON | 12/12 | the nine old cases unchanged |
| Old fixed order (no ranking) | 2/12 | for scale |

These prove the ordering rules on synthetic records. They do **not** prove that pi sounds better on a real call.

### 6.5 Not done, and why

- **Recall phrasing in code.** `speakable` already hides pi guesses, so a hedge field would be dead weight in rooms.
  A phrasing template needs the owner's choice of wording (below) and a listening test.
- **Asking before using sensitive memory.** Research says consent states matter; the spec's privacy rules for
  verified customers already gate memory in rooms. A per-record "ask first" flag would need a schema change and a
  spec decision.
- **Decay and consolidation** (end-of-call summaries merged into long-term memory) touch the memory ledger and
  the reviewer-approved write path (`brain_bridge`); not changed here.
- **Roman Urdu coreference** has no benchmark; only the pointer words list (`wahi`, `uska`, `iska` ...) is a guess to
  test with real transcripts.

### 6.6 Questions for the owner

1. May `PI_MEMORY_V2=1` be set on `pi-room-agent` for the Workzap workspace after a listening test?
2. Preferred wording for a callback: "you mentioned ..." (neutral), "last time you said ..." (assumes it was
   said), or ask first ("I remember you spoke about X, is that still right?")? The last is safest for stale facts.
3. Should an inferred follow-up (not a promise the person made) be allowed at all, and capped per day as OpenClaw does?
