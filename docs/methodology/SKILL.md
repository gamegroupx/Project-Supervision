---
name: game-engineering-methodology
description: Engine- and platform-neutral game development methodology plus enforceable supervision gates for any game project. Covers play-design top-down, playable-space reachability proven by real physics, numeric design and simulation, client/server architecture, deterministic input-tape replay, legacy-data sanitization, art pixel-grid and dimension contracts, VFX alignment, BGM/SFX loudness and loop QA, touch-first UI rules, test pyramid and case spec, user journey, 12-role review scorecard, single-source ownership and anti-duplication gates, redlines, PR/release gates, an incident-driven pitfall playbook, and copy-paste gate scripts. Use when starting a game project, designing systems/numbers/maps, auditing or refactoring a game codebase, crafting art/VFX/audio pipelines, or adding norms, gates and review processes.
---

# Game Engineering & Supervision Methodology

## Purpose

Two reusable layers for **any** game project (H5 / mini-game / App / engine or engine-less; any language):

1. **Engineering methodology** — how to build it right: project framing, top-down play design, playable-space design, numeric design & simulation, architecture, content pipeline (art / VFX / music / SFX), UI & touch, tests, release, user journey.
2. **Supervision methodology** — how to keep every developer (including your future self) on the same rails: norms + gates, anti-duplication (no re-implementing mechanics / systems / numbers in other modules), architecture/design rules, PR & release process, redlines, audit cadence.

Plus a **Pitfall Playbook** — every real incident distilled to `symptom → root cause → fix → permanent guard`, so a new game doesn't repeat the same mistakes.

Contains **no product business rules** — each project's PRD/design docs remain the authority for *what* the game is. These documents define *how* to design, build, verify and police it.

## Reference files (read on demand)

| File | When to read |
| --- | --- |
| `references/engineering-methodology.md` | Starting a project, designing a system / numbers / maps, planning tests/release, writing PRD/architecture docs. Stages 0–7 with gates G0–G7, templates and checklists. |
| `references/supervision-methodology.md` | Adding norms/gates, preventing duplicate implementations, reviewing PRs, auditing a codebase, hardening architecture, onboarding other developers. |
| `references/pitfall-playbook.md` | Design/review self-check and debugging: incidents by category (play/design, numbers, architecture/legacy data, art, VFX, audio, UI/touch, verification/release) + the 20-question starter checklist. |
| `scripts/governance-gates.template.mjs` | Copy into a project as `scripts/governance-gates.mjs`, fill the `CONFIG` block, wire into `npm run gates` / CI. |
| `scripts/playability-bfs.template.mjs` | Copy as `scripts/validate-maps.mjs`: real-physics BFS reachability validator (all standable cells + natural-input policies + goals). Fill `CONFIG.simulateJump`. |
| `scripts/audio-qa.template.py` | Copy as `tools/audio_qa.py`: measures BGM LUFS / SFX peak / head-tail silence with ffmpeg, writes `audio_qa.json` and enforces ranges. |

## Core rules (non-negotiables)

1. **A norm without an executable checker is not a norm.** Every rule ships as a four-piece kit: rule → checker → failure hint (how to fix) → exemption flow. Drop rules that have none.
2. **One concept, one owner, one write entry.** Cross-runtime mirrors must be paired with a `parity` test (constants, formulas, boundaries, end-to-end golden scenario). Make parity red before making the other side green.
3. **Search before you build** (4-step): ownership registry → capability catalog → grep naming conventions → reuse / extend / create. PRs carry a mandatory **reuse declaration**; PRs without it are rejected.
4. **Every incident ends as a checker or a test**, otherwise it is not fixed. Append one entry to the forbidden-pattern list per incident (and to the pitfall playbook).
5. **Numbers first, code second**: currency pool table (faucet/sink) → simulation script with calibration assertions → single-variable A/B → code & docs. Never tune multiple knobs at once.
6. **Server never trusts client absolute values**: independent caps on payouts, idempotency keys, keyed mutex around read-compute-write.
7. **Saves are sacred**: versioned schema, defaults, clamps, round-trip tests, monotonic counters, stale-response guards, three-way field sync gate.
8. **Docs are a truth table**: every item is `implemented (+ test name)` / `not implemented (batch)` / `deprecated`; audits verify item-by-item.
9. **Redlines are non-waivable**: un-capped hard currency, dual reward paths, undisclosed odds, forced ads, punishing owned assets on failure, secrets in client, destructive migrations, bypassing gates, fake verification/replays.
10. **One command for local gates, one for pre-release**: `verify` (types + gates + unit/parity + server tests) and a release checklist (sim + all builds + deploy sync + smoke + store materials + rollback).
11. **Prove playable space with real physics**: reachability (every standable cell + goals) must be proven by a real-physics BFS with **natural input** policies — static path-finding or formulas don't count; re-run on every map/physics change; every scene ships several validated map templates.
12. **Touch first; assets must be seen and heard**: mobile games have no keyboard (no key-only copy, no keycap badges). Art has a dimension contract + screenshot review; VFX matches hitboxes; BGM has loudness/loop assertions; SFX has peak normalization. Every state change gets in-world feedback.
13. **Rules change ⇒ legacy data must be sanitized**: old saves, snapshots, local-cache seeds and bots go through one `sanitizeX` funnel at every boundary + legacy regression tests. Replays are **input tapes re-simulated on the same engine** (quantized input, fixed step, runtime snapshot/restore, side-effect short-circuit) — never fake trails.

## How to apply

- **New project**: follow `engineering-methodology.md` §0→§9 in order; copy the gate script and adapt `CONFIG`; create `docs/OWNERSHIP.md`, `docs/ADRs/`, PR template, review checklists; run the 20-question checklist in `pitfall-playbook.md` §9 at every milestone.
- **Existing project / takeover**: run the gate template first to get a violation list; build the ownership registry; dedupe; then run the roles audit (scorecard in `engineering-methodology.md` §9) and drive the fixes.
- **Every batch**: `gates` (<2s) per change, `verify` before commit, `sim` when touching numbers, maps validator when touching terrain/physics, builds + smoke before release, biweekly role scorecard + residual ledger.
- **Every incident**: reproduce → root cause → minimal fix → regression test → **append checker/blacklist entry + pitfall playbook row** → update docs/ledger.

## Output conventions when applying this skill

- Produce/refresh: `docs/OWNERSHIP.md`, `docs/DEBT.md`, `docs/EVENTS.md`, `docs/ADRs/NNNN-*.md`, `docs/generated/CAPABILITIES.md`, `scripts/governance-gates.mjs`, `scripts/validate-maps.mjs`, `tools/asset_dims.json`, `tools/audio_qa.json`, PR/review templates, audit scorecard.
- Keep every table copy-paste ready; every gate has an ID (`G-*`), a level (`Block/Warn/Review/Audit/Redline`) and a "how to fix" line.
- Never leave a rule that only exists in prose.
