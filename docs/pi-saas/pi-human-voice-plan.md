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
