# tools/knowledge — source references in the AI layer

The `.ai/` records cite the code they describe: a subsystem map names `src/command.cpp:InternalPostBefore`,
a knowledge record names the file its evidence is in. Nothing kept those citations true, so a
renamed file or a removed function left a record that still sent the next worker there.
`refs` reads what git tracks and answers three questions:

| command | answers | exit |
|---|---|---|
| `tools/knowledge/refs check [--strict-lines] [--fix-lines]` | does every file, directory, symbol, anchored line and `tracks` pathspec cited by a record still exist? | 1 naming each one that does not |
| `tools/knowledge/refs locate` | which line does each `path:Symbol` citation name now? | 1 when one names no line or several |
| `tools/knowledge/refs impact <rev-range>` | which records cite or track a file this range changes, and which symbols to re-read? | 0 |
| `tools/knowledge/refs index [--out <file>]` | the reverse index: cited file → records → symbols, as JSON | 0 |
| `tools/knowledge/refs coverage <dir>... [--strict]` | which tracked files under the directories no record's `tracks` attaches to? A `<dir>/**` umbrella is not counted | 0 (1 with `--strict` and a gap) |

`impact` is the incremental half: a diff is mapped to the records it can make stale, instead of
re-reading the repository. Typical ranges:

```bash
tools/knowledge/refs impact HEAD                         # the working tree against HEAD
tools/knowledge/refs impact upstream/master@{1}..upstream/master   # what an upstream fetch moved
tools/knowledge/refs impact "$(git merge-base HEAD master)..HEAD"   # a branch before review
```

A record changed inside the same range is left out (whoever changed it read it). The index is a
rebuildable product: write it under `.ai/local/cache/` (`--out .ai/local/cache/knowledge-refs.json`),
never into a tracked file.

## What is a reference

In a scanned Markdown file, outside fenced code blocks: an inline code span whose first segment is
a top-level entry git tracks — `path`, `path/` (a directory) or `path:Symbol` — each pathspec in
the front matter's `tracks:` list, and each `file:<path>` value of the front matter (a
`provenance.derived_from` entry or a `relations[].target`), which must name a tracked file or
directory: a record that relates to a candidate later promoted to `curated/` fails until it follows
the move. For `A::B::name` the last component must occur as a whole word in
the cited file, so cite a symbol in the file that defines or declares it. A bare line number
(`path:123`) is not verified, only its file: it rots on every upstream rebase, and symbols do not.

A document that promises one line for every citation, such as
[`research/capability-matrix.md`](../../research/capability-matrix.md), is checked with
`--strict-lines`, and there a citation names its line by symbol, never by number, so the document
does not change when code above a cited line moves (two pull requests that each moved lines in a
cited file used to rewrite the same cells and conflict on every merge):

- `path:Symbol` names the symbol's only line (as a whole word), or else its only declaring line
  (`fn name`, `function A::name`, `class`, `const`, `json Name()` at column 0); `A::name` prefers
  the lines that hold the qualified spelling.
- `path:Symbol@text` names the one line that holds the symbol and also the literal `text`
  (`tools/research/mcp-panel/rhai/replan.rhai:kernel@bayes-update`), for a symbol on several lines.

A citation that names no line or several fails, and so do a line number (`path:123`, or the
anchored `path:123:Symbol`) and a span that cites a tracked file but does not parse. `check
--fix-lines` rewrites each anchored `path:123:Symbol` into the line-free form that names the same
line: the first cited line that still holds the symbol, or the line it moved to when that is one
line it can name without guessing; it then adds the first `@text` of that line (a string literal, a
compound identifier, a plain word, in that order) for which the citation names that line alone. A
line it cannot tell apart (two identical lines) keeps its number and fails until a person cites
another symbol, such as the enclosing function. `locate` prints the line each citation names now,
for a reader or a renderer. `surfaces.toml` declares `check --strict-lines --fix-lines` as the
matrix's `sync` and `check --strict-lines` as its `check`, so `tools/surfaces/surfaces sync`
migrates and `surfaces check` (commit hook, gate, CI) fails on a dead or ambiguous citation. A
citation still breaks when another pull request removes, renames or duplicates its symbol; each
branch is green and master's check names it after the merge.

Outside `--strict-lines` an anchored `path:123:Symbol` (or `path:12-14:Symbol`) is still accepted
while that line holds the symbol; a failure names the line the symbol is on now.

Not judged, because they are not claims about this tree: a span with no extension, no trailing `/`
and no symbol that resolves to nothing (a branch such as `research/x`, a method such as
`tools/list`); a path git ignores (`.ai/local/`); and every span of a record whose `status` is
`superseded` or `deprecated`, since history cites what was true then.

The default scan is `.ai/**/*.md` without the vendored rule package (another repository's text);
`--pathspec` replaces it. Nothing in the tool is specific to this repository.

## Where it runs

- `tools/gate.sh change` runs `check` (blocking) and `impact HEAD` (informational).
- Tests: `python3 -m unittest tools/knowledge/test_refs.py` (a throwaway git repository; no network).

## consult — an external model, with derived context and checked citations

`tools/knowledge/consult ask "<question>" --path <p>...` asks another model (ChatGPT through
`codex exec -s read-only`, `llm`, or any command in `CONSULT_CMD`) about this repository. The prompt's
context is what `majordomus context resolve` gives for the paths, nearest first, within `--budget`
lines; `--dry-run` prints it. Every `path` and `path:Symbol` in the answer goes through the same check
as `refs check`, so an invented file or function is named (`UNRESOLVED ...`). The answer and its check
are kept in `.ai/local/cache/consultations/` (`consult list`), never in a tracked file: a model's
statement becomes a record only after a worker verified it (skill `consult-an-external-model`).

Tests: `python3 -m unittest tools/knowledge/test_consult.py` (a stub provider; no network) and
`tools/knowledge/test_focused_context.py` (end to end against this repository: every subsystem map
attaches to the files it tracks, and its citations resolve).
