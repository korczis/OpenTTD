# Strategy post-mortem: why PrismaticAI's strategy was chosen

Post-mortem, 2026-11-23. The owner asked: "how come we chose such a bad strategy at all?" This page
answers from the repository's own records: the battle and duel records under `research/results/`,
git history, the ADRs, the plan's issues and the owner decisions Majordomus recorded. Each strategic
choice is listed with the evidence it rested on, what that evidence measured, and how it turned out
against the real field. The safeguard that came out of it is rule
`project.prismatic-ai-is-judged-against-its-strongest-rival` (a draft rule, saved in [`drafts/strategy-postmortem-rival-gate.patch`](drafts/strategy-postmortem-rival-gate.patch)).

## The short answer

Every decision was judged by a yardstick other than the gap to the strongest rival. The duels
measured PrismaticAI against a copy of itself. The GA scored rank points that tie at second place.
Promotions paired a configuration with the bot's own previous default. The gates judged absolute
health and "never last" on one seed. Each of these improved, and the gap to AAAHogEx did not move.
AAAHogEx won all 15,065 recorded battle matches it played. The figure that would have shown this,
the value ratio to AAAHogEx, could be computed from the records at any time; no decision read it.
The samples behind the decisions were also far smaller than the repository's own noise analysis
says they need, and the conditions they were measured in (1960 starts, 256x256 maps, four BaNaNaS
AIs, copies of the bot) were not those of the live game they were applied to (1950, eight companies,
seven BaNaNaS AIs). In the live game, a re-plan that could have corrected a bad start waited for
per-setting approvals that nobody gave.

## The gap, from the records

The value ratio of the default `PrismaticAI` to `AAAHogEx` in every scored match of the 351
battle records, pooled by the day the record was written (geometric mean over matches; replays and
unfinished matches left out). Derived from `research/results/battle-*.json` alone.

| Day | Matches with AAAHogEx | AAAHogEx won | Default matches | Default / AAAHogEx (geometric) | Best PrismaticAI in the match / AAAHogEx |
|---|---|---|---|---|---|
| 2026-11-19 | 3,536 | 3,536 | 524 | 0.074 | 0.096 |
| 2026-11-20 | 5,468 | 5,468 | 823 | 0.149 | 0.129 |
| 2026-11-21 | 5,035 | 5,035 | 787 | 0.164 | 0.121 |
| 2026-11-22 | 1,026 | 1,026 | 156 | 0.164 | 0.137 |

On 2026-11-19 the fixes that ended last places (autopilot, `df1e05e7d8`) doubled the ratio. After
that, three promotions and about a dozen measured fixes each reported a gain over the bot's previous
self (+30.9%, x1.12, x1.154, +32%, +13.5%, +7%, +5.3%, ...). The ratio to AAAHogEx moved from 0.149
to 0.164.

## Timeline of decisions

"Opponent" is what the evidence measured against. "Held" is whether both arms started from a held
game (`PRISMATIC_START_PAUSED=2`) or a deterministic null-driver match.

| Date | Decision | Evidence it rested on | Opponent | Sample | Held | Outcome against the real field |
|---|---|---|---|---|---|---|
| 2026-07-24 | Prismatic steers a company through the bot's settings (ADR 0007); the bot is "built to be steered by the panel's planner" and stays small without it | architecture; the existing bridge | none | none | - | Default `PrismaticAI` was last in 29 of 37 matches of the first battle edition (`155d18ea`) |
| 2026-11-16 to 11-20 | **Planner first**: the panel's planned start is the strategy; README: "The planned bot won 68 of 80 recorded duels" | 80 duel records (`duel-*.json`) | a copy of PrismaticAI: bus-only (62 of 63 early records ran no train), then the autopilot | 3 seeds (4242, 31337, 20208); 6-120 months | 31 of 80 | 2026-11-23, against the 7 BaNaNaS AIs of the live game, 4 seeds, 10 years: planned 1.0-1.9M, unplanned 2.9-3.8M (-35% to -70%) (owner decision record of 2026-11-23, openttd-36's headless eval) |
| 2026-11-17 | Rule `a-tuning-claim-needs-held-start-pairs`: a default changes on held-start duel pairs on three seeds | a +10.4% that turned out to be noise | "the same unplanned bot" | 3 seeds | yes | Three seeds detect only very large effects: the paired spread is 0.37 in log (`battle.py power`), so the 95% interval of 3 pairs spans about x0.66 to x1.5 |
| 2026-11-19 | **"Never last"** (owner order) and autopilot; the protected bar is last place | edition `155d18ea`: default last in 29 of 37 | the battle field | 37 matches | null driver | Met at once; second place was reached in nearly every match and stopped being informative |
| 2026-11-19 | **GA fitness** = points + 0.1 x log10(value / winner's) - 0.5 x last share, 6 matches a variant (ADR 0036) | design | the battle field, but points tie at 2nd | 6 matches | null driver | `battle.py power`: split-half Kendall tau 0.21, one-seed reliability 0.065, 58 seeds needed for 0.8. The ranking of variants is mostly noise |
| 2026-11-19 to 11-20 | **Promotion** pairs a configuration with the bot's own default; champion (+30.9%, 20 of 20 pairs, later found to come from repeated seeds), elite (x1.12, 40 pairs), g150.0 (x1.154, 36 pairs) | `paired_vs` over battle records | PrismaticAI's previous default | 20-40 pairs | null driver | Default / AAAHogEx 0.149 on 11-20, 0.164 on 11-22 |
| 2026-11-19 | Frozen duel set: the planned bot beats the autopilot by 57-94% | `duel-evidence-audit.md` | the autopilot copy | 3 seeds, 1 run each, 36 months | yes | The audit itself: "No stronger opponent was tested" |
| 2026-11-19 to 11-22 | **Air vs rail vs road**: autopilot flies first (11-19, after `mode_gap:air` in 10 of 10 matches); then "Do not spend idle money on aircraft" and `rich_air=0` (11-22, `13b0b53021`) | replayed A/Bs: rich growth's air lifts -29.2% over 8 matches; `rich_air=0` +35.5% over 6 | the bot's previous self, in the battle's lineups | 6-8 replays | null driver | Condition-dependent: in the live game of seed 15805 trains made 87% of the profit gap (`incident-2026-11-23-live-game-15805.md`); in the owner's live game of 2026-11-23 aircraft made about 80% of it (the coordinator's reading, not yet a committed record). The fitness seed 930967890 is one "where the bot hardly flies" (`2f011f2dbc`) |
| 2026-11-22 to 11-23 | **Yield gates on by default** (`230220c431`): `load_add_min=50`, `road_yield=20`, `air_yield_routes=8` | 4 single matches, live settings, 1950-1956: +31.6%, +21.2%, +10.0%, -13.1% | the bot's previous self | 4 seeds, 1 match each | no pairs | The commit says "not a tuning claim", yet the defaults changed. A day earlier `air_add_full` raised profit per plane 3.4-fold and lowered company value 24-52% (`2f011f2dbc`). The records say the gap is breadth, not yield: "a train of ours does not earn less than one of theirs" (incident 15805). In the live game of 2026-11-23 company 0 held 372k idle with a 300k loan in 1953 |
| 2026-11-17 to 11-23 | **The bot's own line selection**: `NextOwnFreightLine` (production >= 40, nobody transporting, 99-261 tiles), `own_lines` capped, `line_budget` gate | design; replays | - | - | - | 13 own lines in 20 years (knowledge `prismatic-ai-falls-behind-aaahogex-on-breadth-not-caps`); in game 15805 four failed tries used up `own_lines=4` and no rail line was planned after 1954-03; `line_budget` 30000 started lines whose train cost 30649; AAAHogEx had scored the producers it later held on 1950-02-15 |
| 2026-11-22 | **Live start settings** = the top PrismaticAI row of the newest battle record, GA g347.3 (`max_routes=16, invest_min=600, line_budget=40000`) | `battle-20261122T045411-a80cc94a` | the battle field, 1960, 20 years, 4 AIs | 6 scored matches, tied on points with two others and ranked by average value | null driver | Company 0 stalled in 1951; the owner approved raising the limits (`max_routes=30, invest_min=50, line_budget=30000`). The battle's own doctrine called a GA variant "a candidate" that becomes a default only through held-start pairs |
| 2026-11-15 to 11-22 | **Per-company approval of single settings**: every `set_setting` of a re-plan waits for the owner | owner oversight (decision 2026-11-15) | - | - | - | Game 15805: 29 re-plan settings of 1952-05 never reached the bot, which ran its 1950 plan for years. ADR 0038: 83 pending approvals, none approved. 2026-11-22: 25 plans retired unanswered |
| 2026-11-22 | **Rival-relative experiment planned, not run**: I0165 (PrismaticAI vs AAAHogEx, both slot orders, ratio with an interval), I0166 (a change narrows the gap) | external review digest B-42, C-31 | AAAHogEx | planned | planned | Blocked behind I0161 and I0118-I0120; the owner declined an ad hoc run of I0124 the same day |
| 2026-11-23 | Owner starts the fresh co-play game unplanned; re-plan only proposes | openttd-36's headless eval | the 7 BaNaNaS AIs | 4 seeds, 10 years | null driver | Unplanned ranks 2 of 8, with a gap to AAAHogEx of 2.3-6.0x (coordinator's measurement) |

## Where a better choice was visible

- **2026-11-19, the duel audit**: "No stronger opponent was tested: that is a separate
  external-validity question" (`duel-evidence-audit.md`). Planner-first stayed the strategy for
  four more days.
- **2026-11-19, the first battle post-mortems**: "Scaling, not quality. In 1962 PrismaticAI's
  trains earned about 29k each and the winner's about 4k" (`battle-postmortem.md`, edition
  `91a72662`). The later yield gates optimise per-vehicle yield, the opposite lever.
- **2026-11-22, knowledge `prismatic-ai-falls-behind-aaahogex-on-breadth-not-caps`**: "the bot
  runs out of profitable things to build first. The lever is breadth." The line planner was not
  changed for breadth, and the live game ran `own_lines=4`.
- **2026-11-22, `battle.py power`**: the GA score needs 58 seeds for a reliable rank, and a 10%
  margin needs 93 pairs. The GA kept 6 matches a variant; the live settings came from 6 matches.
- **Every battle record since 2026-11-19** holds AAAHogEx's value next to PrismaticAI's on the same
  seed. The ratio table above takes seconds to derive. Nothing read it.
- **2026-11-22, I0165 and I0166**: the rival-relative paired experiment was specified the same day
  the live settings were picked from a leaderboard row.

## Root causes

1. **The objective was never the gap to the strongest rival.** Every yardstick that decided was
   relative to a copy of PrismaticAI (duel wins, promotion pairs, A/B replays) or absolute (health,
   never last). The ratio to AAAHogEx entered only the GA, weighted 0.1, and the post-mortem pages,
   which no gate or decision read.
2. **Sample sizes far below the noise, although the noise was measured.** Six matches a GA variant
   against 58 needed; six matches for the live settings; three seeds in the tuning rule; four
   single matches for the yield gates. Per-seed chaos of 15% and a paired spread of 0.37 were on
   record.
3. **Evidence was measured in one setting and applied in another.** Duels against copies and
   1960 battles on 256x256 maps against four AIs were applied to a 1950 live game of eight
   companies against seven. The fitness gate's seed is one where the bot hardly flies. Mode
   weighting (air vs rail) was settled globally from conditions where it held.
4. **Self-relative gains were accumulated as progress.** Each fix was an A/B against the bot's
   previous self and each promotion against its previous default. Compounded, they read as well
   over +100%. Nothing checked that they added up against the rival, and they did not.
5. **The live control loop was per-setting human approval.** A re-plan arrives as N separate
   settings, each waiting for the owner. None was approved in game 15805, so the strategy could not
   correct itself, and every correction became an owner question.

## The safeguard

Root cause 1 makes the others possible: with the gap to AAAHogEx as the yardstick, small samples,
copy opponents and self-relative gains would have shown up as no change. So the safeguard makes the
gate judge that ratio.

- **Design.** `battle.py fitness`, which `tools/gate.sh change` runs on every change to the bot or
  the battle tooling, plays the default PrismaticAI against AAAHogEx, LuDiAI AfterFix and AdmiralAI
  on three seeds (`battle.json` `fitness.rival`: 930967890, 31337, 1383023900; six years from
  1960). It prints each seed's `value(PrismaticAI) / value(AAAHogEx)` and the geometric mean on
  every run, and fails when the mean is below `fitness.rival.floor`. The floor is 0.85 x the
  baseline measured on master, kept that way by `battle.py check`. Only the ratio judges the
  rival lineup on the two extra seeds; the health checks stay on the fitness seed.
  `BATTLE_FITNESS_JOBS` caps how many game processes it runs at once.
- **Baseline.** BASELINE_PLACEHOLDER
- **Proven against what it must refuse.** PLANNED_PLACEHOLDER
- **Consultation.** Codex (`codex exec --sandbox read-only`) recommended this gate as the routine
  regression guard, but not as the only safeguard: the planned path and live settings stay outside
  it, so promoted and live configurations need evidence of their own against the relevant field.
  It called the floor a provisional tripwire to calibrate on behaviour-neutral changes and known
  regressions under a pinned arena. It also warned that fixed public seeds invite overfitting, and
  that a weakened rival would flatter the ratio. The rule therefore extends to every claim that a
  configuration plays better, keeps the absolute health checks, prints per-seed figures, and
  allows the floor to be raised only with its 15% margin. Gemini could not be consulted (its CLI
  refused this client) and no local Ollama model was installed.
- **Limits.** A tripwire for large regressions, not a tuning instrument: three seeds of six years
  from 1960 is not the live game. Determinism holds for one tree and one binary; arenas with other
  builds differ. The planned path is not judged against the rival. The paired, slot-swapped
  experiment of I0165 is still the instrument for a tuning claim.

## What is still open

- Live start settings are reviewed against the rule, not gated: nothing yet refuses a live game
  started with settings that have no rival ratio.
- The GA's fitness and `promotions` still rank by points and by pairs against the default. A
  promotion that also requires the rival ratio not to fall is the next step.
- The planned path (`PrismaticAI planned`) has no rival floor; it would fail one today.
- The floor is not calibrated on behaviour-neutral changes; seeds are public and fixed.
- I0165 and I0166 (the paired, slot-swapped experiment against AAAHogEx) are not done.
- The aircraft share of the live game's profit gap on 2026-11-23 is the coordinator's reading,
  not a committed record.
