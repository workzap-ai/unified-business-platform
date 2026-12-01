# pi research: Urdu speech, voice latency, memory, skills security

2026-12-01. Three deep-research runs (web search, sources fetched, each claim checked by three
independent verifiers; a claim stays only with 2 of 3 or 3 of 3 votes). The automatic synthesis
step did not run (usage limit), so this summary was written from the verified claims. Vendor
self-reported numbers are marked. Arxiv ids are given as `arXiv:NNNN.NNNNN`.

## 1. Urdu speech-to-text

| Finding | Source |
|---|---|
| Conversational Urdu over internet calls: whisper-large 18.3% WER (17.9% fine-tuned), seamless-large 30.0% (18.8%), MMS-1B 46.4% (42.5%) | arXiv:2409.11252 |
| Read Urdu speech: seamless-large wins (20.6-24.0% WER base, 17.1-18.6% fine-tuned) | arXiv:2409.11252 |
| Whisper-large-v3: ~29% WER on Urdu, ~53% WER on Urdu-English code-switched speech; it translates or transliterates the English words | arXiv:2605.17846 |
| Gemini-2.5-Pro as a transcriber: 2.3% WER, 2.8% with code-switching. Caveat: the reference was made by correcting Gemini's own output, which favours Gemini | arXiv:2605.17846 |
| ElevenLabs Scribe v1: 14.4% WER on Urdu FLEURS (vendor, read speech, not code-switched) | elevenlabs.io/speech-to-text/urdu |
| Whisper-large-v3 writes text on non-speech audio in ~40% of cases; most of it is a few phrases ("thank you", "thanks for watching") | arXiv:2501.11378 |
| A voice detector (Silero VAD) before Whisper cut those hallucinations to ~0.2% | arXiv:2501.11378 |

Not found with numbers: gpt-4o-transcribe on Urdu, Deepgram / Google Chirp / Azure / AssemblyAI on
Urdu code-switching. No independent Roman Urdu STT benchmark.

**For pi:**
1. Keep the neural voice detector in front of STT (pi has it: `meeting_room_nvad`, on for Workzap)
   and the guards added this week (prompt-echo drop, hint echoes). Add the known
   hallucination phrases to the drop list.
2. Run our own benchmark before switching models: 30-50 real Urdu / Roman Urdu / code-switched
   turns from our rooms, scored by a person, against gpt-4o-transcribe, Gemini 2.5 (Pro and
   Flash) as a transcriber, and ElevenLabs Scribe. The published numbers do not cover our mix.
3. Gemini is the strongest candidate on paper for code-switching; it is already a provider in
   `app/ai`, so trying it is a configuration change behind the `stt_live` alias.

## 2. Voice latency (pi today: 3.3-7.3 s to first audio)

| Finding | Source |
|---|---|
| Target: under 1 s end to end feels natural; cascaded STT -> LLM -> TTS is the recommended production default (swappable, debuggable) | docs.livekit.io (pipeline types) |
| Streaming that overlaps the stages is how cascaded pipelines stay fast | docs.livekit.io |
| Twilio's median budget: ~1.1 s mouth to ear; STT 350 ms, LLM first token 375 ms, TTS first byte 100 ms | Twilio latency guide |
| End-of-turn detection is the largest part of STT latency (fixed endpointing ~500 ms) | Twilio latency guide |
| Measured LiveKit pipeline: 1.39 s median perceived latency; LLM first token is the largest and most variable part | voice-agent latency playbook |
| Streaming the stages cut first audio from ~1.6 s to ~0.9 s in one enterprise example (1 of 2 verifiers agreed: weak) | real-time voice stack guide |
| ElevenLabs Flash (fastest) does not support Urdu; only Eleven v3 / v4 list Urdu | elevenlabs.io language list |

**For pi** (the reply model is our biggest stage: 2.4-4.3 s measured):
1. Turn on `meeting_room_stream` for Workzap (built, off): reply tokens stream into TTS sentence
   by sentence. Expected to cut the reply + TTS part most.
2. A faster model for short spoken turns (alias change), keeping the code checks.
3. Streaming STT with partials and a turn-end model instead of a fixed pause: bigger change.
4. TTS: stay on OpenAI for Urdu for now (Flash has no Urdu); measure first-byte time per voice.

## 3. Memory

| Finding | Source |
|---|---|
| Zep on LongMemEval: 55.4% -> 63.8% (gpt-4o-mini), 60.2% -> 71.2% (gpt-4o) vs full context; latency -90%; context 115k -> 1.6k tokens (vendor) | arXiv:2501.13956 |
| DMR barely separates memory systems from full context (98.0% full context) | arXiv:2501.13956 |
| Zep / Graphiti: facts have event time and ingestion time; a contradicted fact is marked invalid, never deleted; newer wins | arXiv:2501.13956 |
| Mem0 on LoCoMo (vendor): full context 72.9%, Mem0g 68.4%, Mem0 66.9%, Zep 66.0%, RAG 61.0%, LangMem 58.1% | arXiv:2504.19413 |
| Independent: Mem0 57.7% vs long-context 92.9% (LoCoMo), 49.0% vs 82.4% (LongMemEval) | arXiv:2603.04814 |
| Flat fact extraction loses time markers, implicit references (role titles) and later updates | arXiv:2603.04814 |
| Memory is cheaper than long context only after ~10 queries on the same history | arXiv:2603.04814 |
| Engram (single author): retrieved context 83.6% vs full context 73.2% on LongMemEval_S with 8x fewer tokens; conflicts resolved cheapest-first, LLM only for ambiguous ones | arXiv:2606.09900 |
| Roman Urdu retrieval: neural model doubles lexical (MRR@10 0.19 vs 0.08); no standard spelling and English mixing break exact matching | lowresnlp 2025 |
| Urdu-script re-ranker MRR@10 0.247: Urdu retrieval is well below English | arXiv:2412.12997 |
| BGE-M3 hybrid (dense + sparse + multi-vector) 70.0 nDCG@10 on 18 languages vs OpenAI text-embedding-3-large 54.9 and BM25 31.9 | arXiv:2402.03216 |

**For pi:**
1. Our lexical-only ranking is the weak point for Roman Urdu (no standard spelling). Add a
   multilingual embedding (BGE-M3 class, or a provider embedding measured on our data) in a hybrid
   with the current ranker; measure on `pi_memory_bench` plus real chats first.
2. Keep facts as records with status (ours already beats flat extraction on provenance) and add
   time: `valid_from` / `valid_to` per fact, invalidate instead of replace (Graphiti/Engram style).
   Our v2 `replaced`/`old` flags are a first step.
3. Resolve conflicts by rules first (same key, owner_said beats pi_inferred, newer wins) and send
   only ambiguous cases to a model, as Engram does.
4. Watch the known failure modes in our extractor: time markers ("since two years"), role titles
   ("my manager"), later updates.
5. Vendor benchmark numbers disagree by 20-35 points; do not buy a memory product on them.

## 4. Skills and agent security

| Finding | Source |
|---|---|
| AgentDojo: 97 tasks, 629 injection cases; GPT-4o 47.7-57.7% attack success with no defence, Claude 3.5 Sonnet 33.9% | arXiv:2406.13352 |
| Best measured defence: a tool filter (only the tools the task needs, decided before untrusted data is read): ~7% attack success | arXiv:2406.13352 |
| Delimiters around tool output barely helped (41.7%); a detector reached 8% but its false positives hurt the agent | arXiv:2406.13352 |
| Adaptive attacks beat 12 published defences at >90% success; spotlighting and sandwiching >95%; PromptGuard, Protect AI, Model Armor >90% | arXiv:2510.09023 |
| Spotlighting alone: >50% -> <2% against static attacks | arXiv:2403.14720 |
| CaMeL: control and data flow only from the trusted request; untrusted data cannot change actions; 77% of AgentDojo tasks with provable security vs 84% undefended | arXiv:2503.18813 |
| Six design patterns (Action-Selector, Plan-Then-Execute, Map-Reduce, Dual LLM, Code-Then-Execute, Context-Minimization): untrusted input must never trigger a consequential action | arXiv:2506.08837 |
| CaMeL's guarantee does not compose across agents (agent-as-tool); with separate trusted/untrusted channels attack success fell to 0.0% | arXiv:2610.05640 |
| GitHub MCP "toxic agent flow": a public issue made an agent leak private repo data; architectural, not fixable by a server patch | Invariant Labs report |

**For pi:**
1. Our skills design already follows the strongest evidence: tools are fixed by code before the
   turn (skill tools only narrow), selection is code, sensitive tools need a person. Keep it.
2. Do not rely on keyword or classifier detection (ours included): adaptive attacks pass them. Use
   them for logging and learning gates only, as we do.
3. Untrusted text (web pages from screen research, transcripts, documents, WhatsApp messages) must
   never choose a tool or an argument for a consequential action. Audit the paths where a model
   reads untrusted text and then calls a tool (WhatsApp tool calls, Level 3 execution).
4. Between agents (router -> specialist, room agent -> analysis), pass untrusted text as data
   with its source marked, never as instructions.
5. Skills from outside a workspace (a marketplace) stay out; drafted skills keep review.

## Next steps proposed (each needs the owner's word)

1. Urdu STT benchmark on our own room audio (small spend).
2. Turn on `meeting_room_stream` for Workzap and measure first audio.
3. Hybrid multilingual retrieval for memory, measured first.
4. Untrusted-text-to-tool audit (no spend).
