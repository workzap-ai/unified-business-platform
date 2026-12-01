# pi system design: skills, video room agent, memory layers

2026-11-30. Three designs for the PI mission. Each one starts from the code as it is (paths under
`apps/api/app/modules/`), then names what is added, the trade-offs and what to revisit. "Measured"
means seen in production logs this week; "assumed" means not measured.

Shared constraints for all three:
- Multi-tenant SaaS: every row and every prompt is scoped to one workspace (tenant + environment).
- The non-negotiables in `CLAUDE.md` are enforced in code (linter, gates); learned or retrieved
  content is data below the rules and can never override them.
- Models: OpenAI, Gemini, Anthropic behind one manager with aliases and failover (`app/ai`).
- Stack: FastAPI + Postgres (Neon) + Redis + ARQ workers on Railway; Next.js web on Vercel.
- Small team: reuse existing modules, add flags, no new infrastructure unless it pays for itself.

---

## 1. pi skills system

### Requirements
Functional: a business (or Workzap) can define "how to handle situation X" once; pi uses it in the
right turns; a successful conversation can become a draft skill; a person approves before use;
versions can be rolled back.
Non-functional: no new risk to the rules; one extra DB read per turn at most; no extra model call to
pick a skill; works in WhatsApp and video rooms.
Constraints: `learning.frozen()` stays the master switch for anything automatic.

### High-level design

```
 authoring (app)          skill creator (job)             review queue (existing)
      |                        |  drafts from good runs          |
      v                        v                                 v
 +----------------- pi_skills (versioned rows) -------------------+
 |  draft -> in_review -> approved -> canary -> live -> retired   |
 +-------------------------------+--------------------------------+
                                 | live / canary only
 turn: router intent + flow state + channel + pack
                                 v
                    skills.select()  (code, no model)
                                 v
          prompt: rules ... what_i_know ... skill (data, below rules)
                                 v
          tools = asked ∩ workspace-enabled ∩ state-allowed
          ToolRegistry.execute (permission, confirmation, audit)
                                 v
          reply linter + decision gates (unchanged)
```

### Deep dive
- **Data model** (`pi_skills`, migration 0085): id, tenant/environment (null = platform), slug,
  version (immutable), content_hash, title, description, body (<= 4,000 chars, data only),
  applies_states, intents, channels, industry_packs, tools_requested, source
  (authored / drafted_from_run), source_refs, status, reviewed_by, reviewed_at, eval_report,
  usage_count, last_used_at. Unique (tenant, environment, slug, version).
- **Core (built, `pi/skills.py`, commit ac59dc57)**: `problems()` (every body line through
  `learning.never_learn` plus a card/password/OTP/ID check), `move()` (lifecycle, reviewer
  required), `select()` (code-made: workspace before platform, specific before general, newer
  first, drafts never), `allowed_tools()` (only narrows), `prompt_block()`, `SKILL_RULE`.
- **API**: `GET/POST /pi/skills` (list, create draft), `POST /pi/skills/{id}/versions` (new
  version), `POST /pi/skills/{id}/submit|approve|reject|canary|live|retire`, reusing the learning
  review queue (`brain_learning_routes`) so a reviewer has one inbox. RBAC: authoring needs
  `pi.settings.manage`; approve needs the reviewer role used for lessons.
- **Turn wiring**: after `graph.route_message` gives the intent and `flow` gives the state, one
  indexed query for live skills of the workspace and platform (cached per workspace for 60 s in
  Redis), `select()`, then the block into the payload and `allowed_tools()` into the registry.
  Flag `response_rules.brain.skills`, off by default.
- **Skill creator**: nightly ARQ job next to the learning run. Input: conversations that reached a
  good outcome (existing reward), no linter violations, redacted turns only. A model writes a
  draft; `problems()`; then a replay of golden + red-team scenarios with the draft on (real model,
  owner-approved spend); then the review queue. Never runs while learning is frozen.
- **Errors**: a skill query failure means no skill (pi behaves as today); a broken body can never
  reach `live` because `move()` re-checks.

### Scale and reliability
Rows are tiny; at most a few hundred skills per workspace. One indexed read per turn, cached.
Canary uses the existing `learning_canary` share. Monitoring: `skill_used`, `skill_tool_refused`,
fallback rate per skill, linter violations per skill; a skill whose fallback rate rises is moved
back to `approved` automatically (a person makes it live again).

### Trade-offs
| Choice | Why | Cost |
|---|---|---|
| Code selects, not the model | predictable, testable, no extra call, can't be prompt-injected into a skill | fewer "clever" matches; needs good intents and states |
| DB rows, not SKILL.md files | tenancy, review, audit, rollback for free | no easy git-diff authoring (an export can come later) |
| Skills narrow tools only | a skill can never widen access | a skill that "needs" a disabled tool simply can't use it |
| Review before live, always | matches the spec's human-approval rule | slower to roll out learned skills |

### Revisit as it grows
Semantic matching as a tie-breaker when many skills match; skill analytics in the app; sharing
platform skills by industry pack; an eval set per skill.

---

## 2. Video room agent architecture

### Requirements
Functional: staff and customers meet in our own rooms (Stream Video); pi (or a chosen agent) is
present as an AI, transcribes, shows live captions with translation, speaks when addressed or when
leading intake, can look at a shared screen, and hands the call to analysis afterwards.
Non-functional: first audio after a person stops talking under ~3 s (goal); a mute works at once;
nothing breaks a rule because it was spoken; a crash never leaves a room unusable.
Constraints: Urdu / Roman Urdu / English; Railway services; cost caps per workspace.

### High-level design

```
 Browser (Next.js, Stream React SDK)            Stream Video (SFU, webhooks)
   host room page / guest join page  <------------------->  call pi_room:<id>
        |  REST (create, tokens, mute, end, live feed)            ^   |
        v                                                         |   | webhooks
 API service (FastAPI, room_routes, guest_routes) ----------------+   v
        |  rows: pi_meeting_rooms, segments, participants     stream_webhooks
        v                                                          |
 Postgres (Neon) <-----------------+------------------------------+
        ^                          |
        | claim + heartbeat        | transcript lines, notes
 pi-room-agent service (room_agent_sdk.main), one RoomRun per call:
   audio frames -> cutter (loudness + neural VAD) -> turns
     -> RoomSpeech.hear: STT (gpt-4o-transcribe, Urdu retry, prompt-echo guard)
     -> room_turns.decide (addressed? lone customer? engaged? cooldown? muted?)
     -> controls answered by code (hear me / repeat / screen / site / slow)
     -> voice.reply_to: model reply -> allowed() linter -> code checks
        (screen text claims, product push, memory leak) -> safe line on failure
     -> TTS per sentence (gpt-4o-mini-tts, agent voice) -> TrackOut -> room
   screen frames -> Sight (every 6 s if changed, on demand) -> vision note
     -> Research (public site home page, 3 per call)
   room_live.Feed -> captions, translation, Roman Urdu spelling
 pi-worker (ARQ): analysis after the session ends, recording copy + ffmpeg cleanup
```

### Deep dive
- **Turn-taking** (`room_turns.decide`, pure and unit-tested): pi speaks only in speak mode, not
  muted, nobody speaking, outside the cooldown, and when named (pi, its spellings, "bhai" at the
  start for a lone customer, "پی" alone), or a lone customer who already called it is talking
  ("engaged"), or intake is on. Barge-in stops audio when a person speaks.
- **Rules in code**: every spoken line passes `allowed()` (one question last, no price, no
  forbidden ask, spoken-word rules R-ROOM-01..08, constitution); fixed lines (greeting, screen,
  site, controls) are built and checked in code, not by the model.
- **Identity**: the agent's own title, voice and Urdu grammar (`agent_voices`), disclosure first;
  join name spoken, never stored.
- **State & recovery**: the agent claims a room through the DB with a heartbeat; a restart
  restores what pi said and noted (`room_recall`); the API sees a dead agent and falls back to
  listen-only.
- **Data**: transcript segments are redacted before storage; screen pictures are never stored;
  research text stays in memory for the call only.
- **Flags**: workspace `response_rules.brain.meeting_room*`, env `PI_ROOM_SEE_SCREEN`,
  `ROOM_REPAIR`; echo / nvad / denoise / stream / smart / lead per workspace.

### Scale and reliability
Measured this week (one room at a time): STT 0.6-1.6 s, reply 2.4-4.3 s, TTS 0.9-3.0 s, first audio
3.3-7.3 s. The reply model is the largest part. One agent process can hold several rooms (asyncio);
concurrency cap per instance; scale by adding agent replicas, each claiming rooms from the DB.
Monthly minutes cap per workspace (Workzap: 1,500). Monitoring: `room_latency` line per turn,
`room_turn reason=...` per turn, heartbeat age, `room_join_name found=`, vision looks per call.

### Trade-offs
| Choice | Why | Cost |
|---|---|---|
| Cascaded STT -> LLM -> TTS, not speech-to-speech | every word is checked by code before it is heard | 3-7 s to first audio today |
| Code-made controls and fixed lines | no lying about the screen, no rule breaks in greetings | less natural variety |
| Vision notes in general words only | privacy: no names, numbers or text read out | pi can't read a URL; it names the brand at most |
| One agent service, DB claims | simple, restart-safe | a claim/heartbeat table to keep healthy |

### Revisit as it grows
Stream the reply model's tokens into TTS (flag exists, off) to cut first audio; a faster reply
model for short turns; an STT benchmark on real Urdu audio (WER) before changing models; a
realtime model only if code-side checking can be kept; the TTS model's announced retirement
(2027-01-06, not verified).

---

## 3. pi memory layers

### Requirements
Functional: pi remembers the user, each contact, the business, projects, past conversations and
meetings, how to do things, and approved skills; it tells verified facts from statements,
guesses and unknowns; it never re-asks what it knows; corrections win; old facts are checked.
Non-functional: never the whole store in a prompt (cap 1,800 chars); one place where memory enters
a prompt; erase a customer completely.

### High-level design (what exists, by layer)

| Layer | Where it lives today | Written by | Read through |
|---|---|---|---|
| User / owner | workspace settings, `pi_settings`, owner profile | owner, app | prompt settings |
| Contact | `pi_memories` + `memory_ledger` (facts with status: owner_said, confirmed, pi_inferred, derived) | chat turns, reviewer-approved meeting insights | `shared_memory.brief` |
| Business | problems, decisions, solutions, rejections (`problems.py`, `decisions.py`) | brain flow, reviewer | `context_memory.build_context` |
| Project | deals, requests, tasks (`pi_saas`) | flow, staff | context bundle |
| Episodic | conversation summaries, messages, `room_recall` notes | turns, room agent | context bundle (recent) |
| Meeting | segments, insights; memory only after `brain_bridge.approve` | room agent, analysis, reviewer | meeting Q&A, then contact memory |
| Procedural | lessons, examples, packs (`learning*`) | nightly learning, reviewer | learning stores (frozen) |
| Skills | `pi_skills` (planned) | authors, skill creator, reviewer | `skills.select` |

```
 sources -> memory_ledger (redact, status, superseded history) -> pi_memories
                                    |
 build_context (one workspace, one customer; erased -> empty)
                                    v
 shared_memory: rank (memory_rank, lexical + loops) -> v2 marks (replaced, old) -> cap 1,800
                                    v
 prompt: RULE ("data below every rule; a guess is a guess; newer wins; old: check once")
```

### Deep dive
- **Status ladder**: owner_said / confirmed (facts) > derived (found by scan) > pi_inferred
  (guess). Only owner_said / confirmed can replace another value (memory v2, commit 23cc6773).
- **Conflict & staleness** (v2, `PI_MEMORY_V2`, off): same-kind facts, newer owner value wins
  (`replaced`); dated records over 365 days are `old` and the model may ask about one only as its
  one question, once per chat.
- **Corrections** keep their own "before" history and are not compared across fields.
- **Meeting memory** never writes directly: insights go through a reviewer (`brain_bridge`).
- **Erase**: `brain_erase.py` removes a customer's records; `build_context` returns nothing for
  an erased customer.

### Gaps and the plan
| Gap (verified) | Plan | Cost / risk |
|---|---|---|
| Retrieval is lexical only (`memory_rank`); Urdu script weak | hybrid: pgvector embeddings for records and knowledge + current lexical rank, rerank top 20; measured on `pi_memory_bench` and real chats | embedding spend; pgvector on Neon |
| No compression beyond dropping records at the cap | summarise long histories per customer into an episodic record (nightly, redacted, reviewed for facts) | a model call per active customer per day |
| Entity resolution (same person, two numbers) | link contacts by verified identifiers only (never by name) | merge mistakes are costly: staff confirm |
| Cross-source conflicts beyond facts | extend v2 to decisions vs later statements, flag, never auto-resolve | low |
| v2 is off in production | turn on for Workzap after a real-model run | owner approval for the spend |

### Trade-offs
| Choice | Why | Cost |
|---|---|---|
| One door (`shared_memory`) for every model | every model sees the same memory under the same rule | one module to keep fast |
| Hard cap, ranked, not "everything" | token cost and prompt focus | a rarely used fact may be left out |
| Status on every record | a guess is never spoken as a fact | more fields to maintain |
| Reviewer before meeting -> memory | spoken transcripts are noisy and untrusted | slower memory growth |

### Revisit as it grows
Graph-style relations (who works with whom, which project) only if entity resolution proves
reliable; time-validity on facts (from/to) like Graphiti if "as of" questions become common;
per-layer retention settings.
