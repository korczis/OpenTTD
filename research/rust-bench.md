# Rust performance benchmarks

How fast the Rust host runs the hot paths of the panel and the planner, measured by criterion
benchmarks in [`tools/research/mcp-rhai/benches/hot_paths.rs`](../tools/research/mcp-rhai/benches/hot_paths.rs),
recorded as `rust-bench/v1` JSON under [`results/`](results/) by
[`tools/research/rust-bench`](../tools/research/rust-bench), and checked for regressions by the
gate's `full` tier.

## What is measured

Each bench calls the crate's own function on the real game capture the Battlebrain tests replay
(`tools/research/schema/fixtures/battlebrain/captures/coplay-8800-1962-05-29`: a 256 x 256 map,
25 towns, the world graph) or on the fixtures the unit tests use. The crate has no library
target, so the bench compiles the modules in by path, as every binary of the crate does. The
groups:

- `json`: parsing large resource payloads (`openttd://world/graph`, `map/ways`, `map`).
- `planner`: the road graph (`graph.rs`), the passenger plan (`plan.rs`), and the whole planner
  pipeline (`plan_pipeline.rs`) without and with rail line pricing and transfer yards.
- `cargo`: freight pairs and the built-in portfolio knapsack (`cargo.rs`).
- `lines`: station sites (`sites.rs`), rail line pricing (`linecost.rs`) and yard proofs
  (`yards.rs`).
- `rhai`: compiling the panel's Rhai libraries, and running `rail_lib` and `director_lib` over
  bot records and events.
- `store`: named queries of the DuckDB store (`bus_sinks.rs` with `sql/queries/`) over a filled
  store file.

An AlgoGlyph kernel is never run. Where the planner calls one, the bench gives it a runner that
answers a straight plan at once, so the numbers are the planner's own cost, not the runner's
(an observer effect to keep in mind: a real `track-planning` call adds its own time). Each bench
is short, with flat sampling, so the suite runs in about a minute after the build.

## Run, record, check

```sh
git config rust-bench.host macbook-pro                   # once per checkout: this machine's name (below)
tools/research/rust-bench run [--host NAME] [--accept]  # cargo bench, then research/results/bench-<UTC time>-<rev8>.{json,md}
tools/research/rust-bench check [--threshold 0.25] [--record FILE | --out FILE]
tools/research/rust-bench render [--check]      # every record's page (tools/surfaces/surfaces sync runs it)
tools/research/rust-bench validate FILE...
```

Run it under a build slot (`~/dev/.build-slot-N`, see the workspace's `.build-slots.README`): the
first run builds the crate in the bench profile. `CARGO_TARGET_DIR` and `CARGO`/`RUSTC` are
honoured. The benches measure the machine as much as the code, so note the load (`uptime`) of every
run you report or commit.

### Which host

A record carries the name of the machine it measured, and a check compares only records of the
same name, OS and CPU count. The name is `--host`, else `RUST_BENCH_HOST`, else the checkout's
`git config rust-bench.host`, else the first label of the hostname; a blank value falls through to
the next. The git config is the one to set: it lives in the checkout's own `.git/config`, which
every linked worktree of the checkout reads, so `tools/gate.sh full` (which passes no `--host`)
finds this host's records without anyone exporting a variable. It is never committed; a second
clone on the same machine sets it again. The hostname fallback is only a last resort: it can name a
person, and macOS renames a host on its own (a `-2` suffix after a name collision on the network),
so `run` refuses to write a record whose name came from it. The machine of the first record is
`macbook-pro`.

A check without a committed record of its host says NOT RUN (exit 3) at once, before anything is
built, and lists the hosts that do have records. Before this, the `full` tier looked for the
hostname, found no record and said NOT RUN on the one host that had a baseline, after building and
running every bench (seen on 2026-11-23). The `full` tier reports that as PARTIAL, which is
the intended outcome on a machine nobody has named or measured.

### What a check compares

`run` compares the new record with the newest record of the same host committed at HEAD (a staged
or edited file is not committed), and writes each bench that regressed into its `baseline`.
`check` does the same for a fresh run, written only where `--out FILE` says (never under
`research/results`, where a file is a baseline), or for `--record FILE`, and exits 1 on any
regression; the cases it cannot judge are [NOT RUN](#when-a-check-is-not-run). Records of different
hosts are never compared: their numbers measure the machine as much as the code. `--record` carries
no load, so the load limit applies to fresh runs only.

A bench regressed when its median grew by more than the threshold (default 25 %) **and** lies above
the baseline's slowest sample. The second condition is the noise guard. These records are taken on
a shared developer machine, where other builds run beside the benches, and a fixed percentage
alone would fail the gate whenever a neighbour was busy. A bench whose baseline samples spread
widely is called slower only once its median leaves that whole spread. A tight bench still fails
at the threshold. The guard trades sensitivity for stability: a slowdown smaller than the
baseline's own spread goes unreported until a record taken on a quieter machine narrows it.

### Reading a check

`run` and `check` print one line per bench, then a summary. An excerpt of a real check on
2026-11-23 (`check --host macbook-pro`, before the load guard below existed, at load 44 on 18
CPUs):

```text
rust-bench check: bench-20261123T034912-11411cdc against bench-20261122T231401-7d2c5d33, 21 benches in both, threshold 25%
  ok            cargo/freight_pairs                  2.52 ms against    2.1 ms  x1.201  (cutoff 2.63 ms)
  regression    json/parse_map                        152 µs against   62.4 µs  x2.434  (cutoff 78 µs)
  ok            planner/pipeline                     16.3 ms against   15.8 ms  x1.034  (cutoff 19.7 ms)
  regression    rhai/rail_lib_lines                  6.26 ms against   4.95 ms  x1.263  (cutoff 6.19 ms)
  21 compared, worst x2.496 (planner/plan_passengers); 7 regressions, 0 over the threshold inside the baseline's spread, 0 new, 0 missing
```

The ratio is the new median over the baseline's. `cutoff` is the median a regression must exceed:
the larger of the baseline median times 1 + threshold and the baseline's slowest sample. `inside
spread` is over the threshold but not past that sample, so not a regression; `new` and `missing`
are benches in one record only, `uncompared` one whose baseline median is zero. The header of a
fresh run also names the load the benches ran at.

### When a check is NOT RUN

A check that cannot be judged says NOT RUN (exit 3), which the `full` tier reports as PARTIAL, never
PASS or FAIL. Each case prints its reason and, where there is one, the command that fixes it:

- no record of this host committed at HEAD (decided before anything is built; see [Which host](#which-host));
- no cargo, or the locked dependencies neither cached nor downloadable;
- a submodule the benches build is not checked out (the AlgoGlyph kernels in a fresh worktree:
  `tools/research/algoglyph-pin install --no-npm`, which the `full` tier runs first, as `change` does);
- the fresh run and the baseline share no bench;
- another toolchain built the fresh run than the baseline (`rustc --version`): another compiler is
  another program;
- **the machine was too busy to measure**: the median of the 1-minute load average sampled every 5 s
  while the benches ran is above `--max-load` (default 1.0) times the CPU count. The comparison is
  printed and not judged, whatever it found. The benches are built first (`cargo bench --no-run`), so
  the build's own load is not taken for the machine's; `--max-load 0` lifts the limit.

Why the load limit: on 2026-11-23 five real runs of the same revision on this host, at load 26 to 46
on 18 CPUs (other agents' release builds), came out 1.2x to 3.3x slower than the baseline (geometric
mean over the 21 benches) and 82 % to 800 % apart from each other, bench by bench; one run called all
21 benches regressions, another 7. The code was the same; only the machine differed. A comparison
made so says nothing about the code in either direction.

### Re-baselining

**The ratchet.** A committed record is the next run's baseline, so committing a slower record would
lower the bar for every later check. `run` therefore refuses to write a record that regresses: it
prints each regression and exits 1 without writing. `run --accept` writes it anyway, saying so,
and the record becomes the new baseline. Use it only when the slowdown is understood and wanted,
and say why in the commit.

`run` also refuses to write a record measured above the load limit, accepted or not: a record slowed
by its machine would excuse a real slowdown of the same size in every later check.

A new baseline, whether accepted or not, is a decision about the gate, so it rests on evidence:

1. Take at least three runs at one revision and one toolchain under a build slot, each with
   `check --out FILE`, so the run-to-run spread of every bench is known. Each must be judged (not
   NOT RUN for load).
2. Compare them with the committed baseline. Replace it only when the three agree **bench by bench**
   (medians within 10 % of each other) and say something the baseline does not: the code got
   faster or slower on purpose, or the baseline is shown to be off. Re-measuring the baseline's own
   revision is the direct test of the latter.
3. Then `run` (with `--accept` if it regresses), and commit the `.json` with its `.md`, the reason,
   the three runs' ratios and their load in the commit message.

The baseline `bench-20261122T231401-7d2c5d33` was kept on 2026-11-23. It was measured while other
builds ran, but its samples are tight (slowest sample at most 1.28x the median on every bench), and
none of the five runs that day met the criterion above (load 26 to 46 on 18 CPUs, up to 800 %
apart). Recording any of them would have loosened the gate by up to that much. It stays until three
judged runs on a quiet machine say otherwise.

Dependencies: the benches run with `--offline` after `cargo fetch --locked`, which is tried offline
first and then online. A host that has neither the crates cached nor the network to download them
reports NOT RUN with cargo's reason, never FAIL. A lock file out of date is a FAIL.

A record is committed like any other result: commit the `.json` and its derived `.md` together.
The page is never edited by hand; `tools/surfaces/surfaces check` (the `rust-bench` generator of
`surfaces.toml`) fails while one is stale.

## The record

The schema is [`tools/research/schema/rust-bench.v1.json`](../tools/research/schema/rust-bench.v1.json);
the tool validates every record it writes or reads against it. Times are nanoseconds per
iteration: `mean`, `median` and `stddev` are criterion's estimates, `min` and `max` the fastest and
slowest sample, `samples` their count. `throughput` is `null`, or `{kind, per_iteration}` with
`kind` one of `bytes`, `elements`, `bits` when the bench declares what one iteration processes.
`tree_dirty` says an input of the benches held uncommitted changes when they were built: the
crate, its path dependencies (`tools/research/real-world`, the AlgoGlyph submodule), the panel's
Rhai scripts or the schema fixtures.

## Where it runs

| Where | What | Outcome |
|---|---|---|
| `tools/gate.sh full` | `rust-bench check` against this host's newest record (host named by `RUST_BENCH_HOST` or `git config rust-bench.host`) | fails on a regression; NOT RUN (PARTIAL) without a record of this host |
| `tools/gate.sh change` | nothing: the tier stays fast | NOT APPLICABLE |
| CI, `research-rust.yml` | `cargo bench --no-run`, the tool's tests, every record validated, every page current | the benchmarks are compiled, never run: hosted runners vary run to run |
