---
schema: feature/v1
id: research-instrumentation
kind: feature
title: Compile-gated research instrumentation
short_title: Instrumentation
headline: Internal state becomes observable in research builds and provably absent from every other build.
summary: OPTION_RESEARCH_INSTRUMENTATION (default OFF) compiles RESEARCH-ONLY hooks such as the read-only research_status console command.
status: stable
weight: 20
featured: true
areas: [observability]
audiences: [coding-agent, research-owner]
rules: [project.research-code-is-gated-and-labelled, project.game-state-mutates-only-through-commands]
docs: [research/tooling.md]
adrs: [adr-0004]
related: [research-experiment-cli, embedded-mcp-server]
tags: [instrumentation, cmake, console]
---

## What it does

`research_status` prints one line: instrumentation state, tick, date, vehicle and company
counts. It mutates nothing.

## What it does not do

It is not a stable API, and an instrumented result says nothing about release behaviour without
separate evidence.

## Maturity

`stable`, graded 2026-11-25 against [the levels](README.md#maturity-levels).

- **shipped**: `cmake/Options.cmake:OPTION_RESEARCH_INSTRUMENTATION@AGENTS.md`, which defines the macro
  `OTTD_RESEARCH_INSTRUMENTATION` (`cmake/Options.cmake:add_definitions@DOTTD_RESEARCH_INSTRUMENTATION`); the command
  `src/console_cmds.cpp:ConResearchStatus` inside its guard
  (`src/console_cmds.cpp:ConResearchStatus`).
- **tested**: the gate's checks of both halves of the headline: a research build carries
  `research_status` (`tools/gate.sh:research_status@$(strings `), a default build carries no string naming
  research (`tools/gate.sh:default_build_free_of_research@default_build_free_of_research()`), and every source line naming
  research is inside a guard (`tools/gate.sh:research_code_is_guarded@research_code_is_guarded()`).
- **gated**: `tools/gate.sh change` runs the second and third (`tools/gate.sh:cmd_change@cmd_change()`,
  `tools/gate.sh:default_build_free_of_research@$status`); the research tier
  (`tools/gate.sh:cmd_research@cmd_research()`) runs the first.
- **documented**: `research/tooling.md`.
