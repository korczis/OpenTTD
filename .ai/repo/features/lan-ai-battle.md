---
schema: feature/v1
id: lan-ai-battle
kind: feature
title: LAN AI battle between company AIs on every reachable machine
short_title: AI battle
headline: Every SSH-reachable machine runs headless free-for-all matches between PrismaticAI and BaNaNaS AIs, the leaderboard is a derived record, and a browser dashboard shows the run live.
summary: tools/research/ai-battle/battle.py discovers arenas on the local /24, exports PrismaticAI and a read-only referee Game Script from a commit, schedules null-driver matches onto every arena without end, replays some on another arena to measure cross-machine determinism, and writes research/results/battle-*.json from which the README leaderboard is derived.
status: stable
weight: 45
areas: [agent-integration]
audiences: [prismatic-integrator]
rules: [project.battle-records-are-reproducible, project.prismatic-ai-passes-the-headless-fitness-check, project.prismatic-ai-is-never-last, project.docs-are-derived-and-current, project.a-tuning-claim-needs-held-start-pairs]
docs: [research/ai-battle/README.md]
adrs: [adr-0035, adr-0036, adr-0021, adr-0025]
related: [prismatic-bridge, research-experiment-cli, layered-validation-gate]
tags: [ai-battle, prismatic-ai, determinism, cluster, dashboard]
---

## What it does

`discover` scans the local /24 for SSH and writes the arenas it finds (with an OpenTTD binary) to
a local hosts file. `prepare` builds the arena bundle: OpenGFX, the BaNaNaS contestants `fetch`
downloaded, and PrismaticAI and the `BattleReferee` Game Script exported from one commit. `run`
rsyncs the bundle to each arena and fills its slots with 20-year free-for-all matches
(`-v null:ticks=N`, one isolated `HOME` per match). It reads the referee's quarterly lines over
SSH, kills a stalled match, replays every few matches on another arena, and serves the dashboard
on loopback. `report` writes the record, and `check` keeps the record and the README leaderboard
derived in `tools/gate.sh change`.

The orchestrator also watches itself. Every contestant of every match carries live `anomalies`
(`fleet_drop`, `squirrel_errors`, `no_vehicles`), and a new one is an `ALERT` in the event log
and on the dashboard. `fitness` runs the working tree's PrismaticAI in one short deterministic
match and fails on a crash or a collapsing fleet, in `tools/gate.sh change` whenever the bot or
the tooling changes (rule `project.prismatic-ai-passes-the-headless-fitness-check`). The API
(`/api/state`, `/api/stream` server-sent events, `/api/matches/{id}`, OpenAPI with Swagger UI at
`/docs`) serves the dashboard and any other client. PrismaticAI enters as default, solo-max, and
self-steward: solo-max plus the opt-in in-bot steward that keeps its lines growing without the
panel (knowledge `prismatic-ai-without-a-steward-keeps-one-train-per-line`). Every finished
match gets a post-mortem of where each loser fell behind, and all samples, standings,
post-mortems, throughput and events go to `~/ttd-battle/results/battle.sqlite`, readable through
`/api/query`. PrismaticAI with no settings (autopilot) and self-steward are never last (rule
`project.prismatic-ai-is-never-last`).

A genetic algorithm tunes PrismaticAI's settings inside the battle (ADR 0036): a population of
variants on common seeds, fitness from points per match and the value gap to the winner,
elitism, crossover and mutation, one record and one edition per generation, at `/api/tuning`.

## What it does not do

It does not hand the panel's planner lines to PrismaticAI. The bot plays alone, so a battle
result is not a held-start duel and does not justify changing a default (rule
`project.a-tuning-claim-needs-held-start-pairs`). It does not build OpenTTD on an arena; a machine
without a binary is listed and skipped. It does not compare one edition with another. `ablate`,
by contrast, runs the working tree's PrismaticAI in several settings variants on one seed and
records the standings under `research/results/ablation-*`. Why each company won or lost is not
yet part of every match record (milestone `every-battle-match-explains-itself`, I0118-I0124). The dashboard
is not a page of the panel shell.

## Maturity

`stable`, graded 2026-11-25 against [the levels](README.md#maturity-levels).

- **shipped**: `tools/research/ai-battle/battle.py:cmd_prepare`,
  `tools/research/ai-battle/battle.py:cmd_report`,
  `tools/research/ai-battle/battle.py:cmd_check` and
  `tools/research/ai-battle/battle.py:cmd_fitness`; the records
  `research/results/battle-20261119T053541-155d18ea.json` and the others of `research/results/`.
- **tested**: `tools/research/test_ai_battle.py`, among its cases `cmd_fitness` end to end against
  a fake game binary (`tools/research/test_ai_battle.py:test_fake_match_with_two_prismatic_companies_on_one_mine_fails`).
- **gated**: `tools/gate.sh change` runs `battle.py check` (`tools/gate.sh:check@project.battle-records-are-reproducible`) and every
  `test_*.py` under line tracing (`tools/gate.sh:changed@every`), and so does CI
  (`.github/workflows/surfaces.yml:changed@changed-lines`).
- **documented**: `research/ai-battle/README.md`.
