# pi skills: reusable, reviewed procedures (PI mission Phase 2 + 5)

Status: design, 2026-11-30. Nothing built yet. Owner chose this as the next phase.

## Why

pi has no "skill" today (verified: no skill or procedure concept in `app/`). It does have every
piece a skill needs, spread out: a tool registry with permissions and confirmations, versioned agents,
a learning lifecycle with review and canary, an owner-approved executor (Level 3). A skill ties them
together: a named, versioned way of handling one kind of situation, that a person approved.

## What the reference projects taught (Phase 2, sources read 2026-11-30)

| Project (licence) | Take | Leave |
|---|---|---|
| Agent Skills spec / awesome-agent-skills (MIT list) | name + short description always visible, body loaded only when chosen (small prompt) | free-form metadata maps, `allowed-tools` granting tools in advance |
| Hermes Agent (MIT) | immutable versions with a content hash, usage counts, rollback, a scanner for injection and exfiltration, "stale" marking of unused skills | agents writing live skills with review off (its default), LLM merging of skills, executable `scripts/` |
| OpenClaw (MIT) | skills from outside are untrusted code; immutable revisions; refuse stale edits | per-skill env or API keys, marketplace installs, treating an allowlist as security |
| mem0 / Graphiti (Apache-2.0 for Graphiti) | "version it and revalidate" a learned procedure; facts carry when they were true | nothing to build on for skills |

## Design

**Record** (`pi_skills`, migration 0085, additive): `id`, `tenant_id`/`environment_id` (null = a
platform skill), `slug`, `version` (each version immutable), `content_hash`, `title`,
`description` (<= 300 chars, for people), `body` (<= 4,000 chars, data only, never code),
`applies_states` (subset of `flow.py`'s 22 states), `intents` (from `graph.AGENTS`), `channels`
(`whatsapp`, `meeting`), `industry_packs`, `tools_requested` (names from `tools/catalog.py`),
`source` (`authored`, `drafted_from_run`), `source_refs` (redacted run ids), `status`
(`draft`, `in_review`, `approved`, `canary`, `live`, `retired`), `reviewed_by`, `reviewed_at`,
`eval_report` (json), `usage_count`, `last_used_at`.

**Selection is code, not the model.** The candidates are the live skills whose state, intent, channel
and pack match the turn (intent from the existing router, `graph.route_message`). One match is used;
several are ordered by a fixed priority (platform after workspace, newer version first). The body is
loaded only for the chosen skill. No match means pi behaves exactly as today.

**Permissions only narrow.** Tools a skill may use = `tools_requested` ∩ the workspace's enabled tools
(`ToolRegistry`, `PiAgentTool`) ∩ what the flow state allows. Every call still goes through
`ToolRegistry.execute` (scope, permission, confirmation tokens, `PiToolCall` audit). A skill can never
add a tool or skip a confirmation. Skills that change data use the Level 3 executor, not a new one.

**Rules stay on top.** A skill body is data placed below the constitution, like learned content. Every
reply still goes through the linter and the decision gates. The non-negotiables (AI disclosure, one
question last, no price while listening, no payment in chat, reviewer approves documents) cannot be
changed by a skill, and a body that tries is refused at write time.

**Write-time checks** (every new version, authored or drafted): length caps; `learning.INJECTION`
(now multilingual) and `RULE_OVERRIDE`; price, payment, OTP and card wording; personal data
(`memory_ledger.redacted` must leave the body unchanged); tools must exist in the catalog; states and
intents must exist. A failure keeps the version in `draft` with the reasons.

**Skill creator** (Phase 5 "turn a successful workflow into a skill"):
1. A finished run with a good reward and no linter violations can propose a draft. A model writes it
   from redacted turns only. Off while `learning.frozen()`.
2. Write-time checks, then a replay of the golden and red-team scenarios with the skill on (real model:
   costs money, run only on approval).
3. A person sees the diff against the previous version and the eval report, and approves or rejects,
   in the existing learning review queue (`brain_learning_routes`).
4. `canary` on a share of one workspace's chats (`learning_canary`), then `live`. Rollback points back
   to an earlier immutable version.

## Build order

1. Core, no live effect: model + migration 0085, write-time checks, selection, permission intersection,
   lifecycle transitions; unit tests. (this step)
2. Review API on the existing learning queue; owner-authored skills from the app.
3. Wiring into the turn (behind a per-workspace flag `response_rules.brain.skills`, off).
4. Skill creator drafts from runs (behind `learning.frozen()` and a flag).
5. Real-model eval of skills (owner approves the spend).

## Not doing

Skills that run code, skills from a marketplace or uploaded by tenants without the same review, a skill
granting tools, agents publishing skills without a person, LLM merging of skills.
