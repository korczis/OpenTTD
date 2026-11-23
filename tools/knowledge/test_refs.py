#!/usr/bin/env python3
"""Tests for refs.py against a throwaway git repository: python3 -m unittest tools/knowledge/test_refs.py"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("refs", HERE / "refs.py")
refs = importlib.util.module_from_spec(spec)
sys.modules["refs"] = refs
spec.loader.exec_module(refs)

RECORD = """---
schema: context/v1
id: probe
status: active
tracks:
  - 'src/net/**'
---

# Probe

- `src/net/server.cpp:Server::Accept` accepts.
- `src/core/pool.hpp:Pool` and the `src/core/` directory.
- A branch `research/topic` and a method `tools/list` are not paths.
- A local path `.ai/local/state` is ignored.

```
`src/gone.cpp` inside a fence is not read
```
"""


def sh(root: Path, *args: str) -> str:
    return subprocess.run(args, cwd=root, check=True, capture_output=True, text=True).stdout


class RefsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        sh(self.root, "git", "init", "-q", "-b", "main")
        sh(self.root, "git", "config", "user.email", "t@example.invalid")
        sh(self.root, "git", "config", "user.name", "t")
        self.write("src/net/server.cpp", "void Server::Accept() {}\n")
        self.write("src/core/pool.hpp", "template <class T> struct Pool {};\n")
        self.write("research/notes.md", "notes\n")
        self.write("tools/x.sh", "true\n")
        self.write(".gitignore", ".ai/local/\n")
        self.write(".ai/repo/map/README.md", RECORD)
        self.commit("base")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write(self, path: str, text: str) -> None:
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def commit(self, msg: str) -> str:
        sh(self.root, "git", "add", "-A")
        sh(self.root, "git", "commit", "-q", "-m", msg)
        return sh(self.root, "git", "rev-parse", "HEAD").strip()

    def run_cli(self, *argv: str) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = refs.main(["--repo", str(self.root), *argv])
        return code, buf.getvalue()

    def test_check_passes_on_resolving_references(self) -> None:
        code, out = self.run_cli("check")
        self.assertEqual(code, 0, out)
        self.assertIn("0 failure(s)", out)

    def test_fence_branch_method_and_ignored_paths_are_not_references(self) -> None:
        repo = refs.Repo.load(self.root)
        labels = {r.label() for r in refs.scan(repo, ".ai/repo/map/README.md")}
        self.assertEqual(labels, {"tracks 'src/net/**'", "src/net/server.cpp:Server::Accept",
                                  "src/core/pool.hpp:Pool", "src/core"})

    def test_missing_symbol_file_and_empty_tracks_fail(self) -> None:
        self.write(".ai/repo/bad/README.md", "---\nid: bad\ntracks:\n  - 'lib/**'\n---\n\n"
                   "`src/net/server.cpp:Reject` and `src/net/client.cpp` and `src/nowhere/`\n")
        code, out = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("does not contain 'Reject'", out)
        self.assertIn("src/net/client.cpp is not a tracked file", out)
        self.assertIn("src/nowhere is not a directory", out)
        self.assertIn("tracks 'lib/**' matches no tracked file", out)

    def test_front_matter_file_values_must_resolve(self) -> None:
        # A curated record kept relating to its candidate after the candidate was promoted (moved to
        # curated/): majordomus only warned, and the reader was sent to a file that no longer exists.
        self.write(".ai/repo/knowledge/k.md", "---\nid: k\nprovenance:\n  derived_from:\n"
                   "    - file:src/net/server.cpp\n    - \"file:src/core\"\n    - issue:I0001\n"
                   "relations:\n  - type: relates_to\n    target: file:research/gone.md  # moved\n"
                   "  - type: documents\n    target: file:tools/x.sh\n---\n\nBody `file:src/nope.cpp`.\n")
        repo = refs.Repo.load(self.root)
        got = {(r.line, r.label(), r.kind) for r in refs.scan(repo, ".ai/repo/knowledge/k.md")}
        self.assertEqual(got, {(5, "src/net/server.cpp", "file"), (6, "src/core", "dir"),
                               (10, "research/gone.md", "file"), (12, "tools/x.sh", "file")})
        code, out = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn(".ai/repo/knowledge/k.md:10: research/gone.md is not a tracked file", out)
        self.assertNotIn("src/nope.cpp", out)
        self.write(".ai/repo/knowledge/k.md", "---\nid: k\nstatus: superseded\n"
                   "relations:\n  - target: file:research/gone.md\n---\n")
        self.assertEqual(self.run_cli("check")[0], 0)
        self.write(".ai/repo/knowledge/k.md", "no front matter: file:research/gone.md\n")
        self.assertEqual(self.run_cli("check")[0], 0)

    def test_untracked_new_record_is_checked_before_git_add(self) -> None:
        self.write(".ai/repo/new/README.md", "`src/net/server.cpp:Missing`\n")
        code, out = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn(".ai/repo/new/README.md", out)

    def test_inside_a_hook_a_file_written_but_not_added_does_not_resolve(self) -> None:
        # A record citing an unadded file would pass a pre-commit check and fail in CI, whose
        # checkout does not have it: inside a hook (GIT_INDEX_FILE set) only the index counts.
        self.write("src/net/client.cpp", "void Client::Join() {}\n")
        self.write(".ai/repo/new/README.md", "`src/net/client.cpp:Client::Join`\n")
        sh(self.root, "git", "add", ".ai/repo/new/README.md")
        code, out = self.run_cli("check")
        self.assertEqual(code, 0, out)
        old = os.environ.get("GIT_INDEX_FILE")
        os.environ["GIT_INDEX_FILE"] = str(self.root / ".git" / "index")
        try:
            code, out = self.run_cli("check")
        finally:
            if old is None:
                os.environ.pop("GIT_INDEX_FILE")
            else:
                os.environ["GIT_INDEX_FILE"] = old
        self.assertEqual(code, 1, out)
        self.assertIn("src/net/client.cpp:Client::Join is not a tracked file", out)

    def test_superseded_record_is_history_and_not_judged(self) -> None:
        self.write(".ai/repo/old/README.md", "---\nid: old\nstatus: superseded\n---\n\n`src/gone.cpp`\n")
        code, _ = self.run_cli("check")
        self.assertEqual(code, 0)

    def test_index_maps_files_to_records_with_symbols(self) -> None:
        code, out = self.run_cli("index")
        self.assertEqual(code, 0)
        files = json.loads(out)["files"]
        self.assertEqual(files["src/net/server.cpp"][".ai/repo/map/README.md"], ["Server::Accept"])
        self.assertIn(".ai/repo/map/README.md", files["src/core/pool.hpp"])

    def test_impact_names_records_and_symbols_to_reread(self) -> None:
        base = sh(self.root, "git", "rev-parse", "HEAD").strip()
        self.write("src/net/server.cpp", "void Server::Accept() { /* changed */ }\n")
        self.write("src/core/new.hpp", "struct New {};\n")
        self.write("tools/x.sh", "false\n")
        self.commit("change")
        code, out = self.run_cli("impact", f"{base}..HEAD", "--json")
        self.assertEqual(code, 0)
        recs = json.loads(out)["records"]
        hit = recs[".ai/repo/map/README.md"]
        self.assertEqual(hit["src/net/server.cpp"]["symbols"], ["Server::Accept"])
        self.assertEqual(hit["src/net/server.cpp"]["via"], "reference")
        self.assertIn("src/core/new.hpp", hit)  # through the src/core/ directory reference
        self.assertNotIn("tools/x.sh", hit)

    def test_impact_skips_a_record_changed_in_the_same_range(self) -> None:
        base = sh(self.root, "git", "rev-parse", "HEAD").strip()
        self.write("src/net/server.cpp", "void Server::Accept() { /* changed */ }\n")
        self.write(".ai/repo/map/README.md", RECORD + "\nReviewed.\n")
        self.commit("change with review")
        _, out = self.run_cli("impact", f"{base}..HEAD", "--json")
        self.assertEqual(json.loads(out)["records"], {})

    def test_impact_reports_a_deleted_file_through_tracks(self) -> None:
        base = sh(self.root, "git", "rev-parse", "HEAD").strip()
        sh(self.root, "git", "rm", "-q", "src/net/server.cpp")
        self.commit("delete")
        _, out = self.run_cli("impact", f"{base}..HEAD", "--json")
        entry = json.loads(out)["records"][".ai/repo/map/README.md"]["src/net/server.cpp"]
        self.assertEqual(entry["status"], "D")

    def test_an_ignored_directory_that_does_not_exist_here_is_still_ignored(self) -> None:
        # `.ai/local/` is a directory pattern, and a fresh checkout has no `.ai/local` at all.
        self.assertFalse((self.root / ".ai/local").exists())
        self.write(".ai/repo/local/README.md", "`.ai/local` and `.ai/local/state` are this checkout's own\n")
        code, out = self.run_cli("check")
        self.assertEqual(code, 0, out)

    def test_line_citation_checks_the_file_only(self) -> None:
        self.write(".ai/repo/lines/README.md", "`src/net/server.cpp:999` and `src/net/gone.cpp:12-14`\n")
        code, out = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("src/net/gone.cpp:12-14 is not a tracked file", out)
        self.assertNotIn("server.cpp", out)

    MATRIX = ("| row | code |\n|---|---|\n"
              "| accept | `src/net/server.cpp:2:Accept` |\n"
              "| range | `src/net/server.cpp:1-3:Server::Reject` |\n")

    def write_server(self) -> None:
        self.write("src/net/server.cpp", "// header\nvoid Server::Accept() {}\nvoid Server::Reject() {}\n")

    def test_an_anchored_line_must_hold_its_symbol(self) -> None:
        # Outside --strict-lines an anchored line is still accepted while it holds its symbol.
        self.write_server()
        self.write("research/matrix.md", self.MATRIX)
        code, out = self.run_cli("check", "--pathspec", "research/matrix.md")
        self.assertEqual(code, 0, out)
        self.assertIn("2 reference(s) in 1 record(s), 0 failure(s)", out)
        # The symbol moved down a line: named with where it is now and the line-free citation.
        self.write("src/net/server.cpp", "// header\n// moved\nvoid Server::Accept() {}\nvoid Server::Reject() {}\n")
        code, out = self.run_cli("check", "--pathspec", "research/matrix.md")
        self.assertEqual(code, 1, out)
        self.assertIn("src/net/server.cpp:2:Accept does not hold 'Accept' there; it is on line 3 "
                      "(--fix-lines rewrites it as src/net/server.cpp:Accept)", out)
        self.assertIn("src/net/server.cpp:1-3:Server::Reject does not hold 'Reject' there; it is on line 4", out)
        self.assertIn("2 failure(s)", out)
        # Gone altogether: no line to move to.
        self.write("src/net/server.cpp", "// header\nvoid Server::Join() {}\n")
        code, out = self.run_cli("check", "--pathspec", "research/matrix.md")
        self.assertEqual(code, 1)
        self.assertIn("src/net/server.cpp:2:Accept does not contain 'Accept'", out)
        self.assertIn("src/net/server.cpp:1-3:Server::Reject does not contain 'Reject'", out)
        # Two calls and no declaration: nothing names one of them without guessing.
        self.write("src/net/server.cpp", "x\nAccept();\nx\nx\nAccept();\n")
        self.write("research/matrix.md", "`src/net/server.cpp:3:Accept`\n")
        _, out = self.run_cli("check", "--pathspec", "research/matrix.md")
        self.assertIn("it is on line 2, 5 (ambiguous: edit the citation)", out)

    def test_many_occurrences_are_listed_five_at_most(self) -> None:
        self.write("src/net/server.cpp", "x\n" + "Accept\n" * 7)
        self.write("research/matrix.md", "`src/net/server.cpp:1:Accept` `src/net/server.cpp:Accept`\n")
        code, out = self.run_cli("check", "--pathspec", "research/matrix.md")
        self.assertEqual(code, 1)
        self.assertIn("it is on line 2, 3, 4, 5, 6 ...", out)
        _, out = self.run_cli("check", "--pathspec", "research/matrix.md", "--strict-lines")
        self.assertIn("src/net/server.cpp:Accept names 7 lines (2, 3, 4, 5, 6 ...)", out)

    def test_strict_lines_refuses_every_line_number(self) -> None:
        self.write_server()
        self.write("research/matrix.md", "`src/net/server.cpp:2` `src/net/server.cpp:7-9` "
                                         "`src/net/server.cpp:2:Accept`\n")
        code, out = self.run_cli("check", "--pathspec", "research/matrix.md")
        self.assertEqual(code, 0, out)  # without the flag a bare line checks only the file
        code, out = self.run_cli("check", "--pathspec", "research/matrix.md", "--strict-lines")
        self.assertEqual(code, 1)
        self.assertIn("src/net/server.cpp:2 cites a line number, which moves with every edit above "
                      "it (cite path:Symbol, or path:Symbol@text with a text only that line holds)", out)
        self.assertIn("src/net/server.cpp:7-9 cites a line number", out)
        self.assertIn("src/net/server.cpp:2:Accept cites a line number, which moves with every edit "
                      "above it (--fix-lines rewrites it as src/net/server.cpp:Accept)", out)
        self.assertIn("3 failure(s)", out)

    def test_a_symbol_citation_names_one_line_wherever_the_code_moves(self) -> None:
        self.write("tools/x.rs", "fn other() { portfolio(1) }\n\npub fn portfolio(c: u8) -> u8 {\n    c\n}\n")
        self.write("tools/y.nut", 'x = kernel("bayes-update", 1);\ny = kernel("pert-monte-carlo", 2);\n')
        self.write("src/net/server.cpp", "void Client::Accept() {}\nvoid Server::Accept() {}\n")
        matrix = ("| a | `tools/x.rs:portfolio` `tools/y.nut:kernel@pert-monte-carlo` |\n"
                  "| b | `src/net/server.cpp:Server::Accept` `src/net/server.cpp:Accept()` |\n")
        self.write("research/matrix.md", matrix)
        code, out = self.run_cli("check", "--pathspec", "research/matrix.md", "--strict-lines")
        self.assertEqual(code, 1, out)
        # Two declarations and no qualifier: ambiguous. The qualified one is named.
        self.assertIn("src/net/server.cpp:Accept() names 2 lines (1, 2)", out)
        self.assertIn("1 failure(s)", out)
        code, out = self.run_cli("locate", "--pathspec", "research/matrix.md")
        self.assertEqual(code, 1)
        self.assertIn("research/matrix.md:1: tools/x.rs:portfolio -> tools/x.rs:3", out)
        self.assertIn("tools/y.nut:kernel@pert-monte-carlo -> tools/y.nut:2", out)
        self.assertIn("src/net/server.cpp:Server::Accept -> src/net/server.cpp:2", out)
        self.assertIn("src/net/server.cpp:Accept() -> ? (names 2 lines (1, 2)", out)
        # Lines move above every cited symbol: the document and its check do not change.
        self.write("src/net/server.cpp", "// a\n// b\nvoid Client::Accept() {}\nvoid Server::Accept() {}\n")
        self.write("tools/x.rs", "// moved\n" * 40 + (self.root / "tools/x.rs").read_text())
        self.write("research/matrix.md", matrix.replace(" `src/net/server.cpp:Accept()`", ""))
        code, out = self.run_cli("check", "--pathspec", "research/matrix.md", "--strict-lines", "--fix-lines")
        self.assertEqual(code, 0, out)
        self.assertNotIn("REWROTE", out)
        _, out = self.run_cli("locate", "--pathspec", "research/matrix.md")
        self.assertIn("tools/x.rs:portfolio -> tools/x.rs:43", out)
        # A text no line holds beside its symbol, and a symbol that is gone.
        self.write("research/matrix.md", "`tools/y.nut:kernel@knapsack` `tools/y.nut:Gone`\n")
        code, out = self.run_cli("check", "--pathspec", "research/matrix.md")
        self.assertEqual(code, 1)
        self.assertIn("tools/y.nut:kernel@knapsack has no line that holds both 'kernel' and 'knapsack'", out)
        self.assertIn("tools/y.nut:Gone does not contain 'Gone'", out)
        code, out = self.run_cli("locate", "--pathspec", "research/matrix.md")
        self.assertIn("tools/y.nut:Gone -> ? (does not contain 'Gone')", out)

    def test_a_citation_that_does_not_parse_fails_only_when_strict(self) -> None:
        self.write_server()
        self.write("research/matrix.md", "`src/net/server.cpp:Accept@` `src/net/server.cpp:12:` "
                                         "`src/net/gone.cpp:12:` `docs:not-a-path`\n")
        code, out = self.run_cli("check", "--pathspec", "research/matrix.md")
        self.assertEqual(code, 0, out)
        code, out = self.run_cli("check", "--pathspec", "research/matrix.md", "--strict-lines")
        self.assertEqual(code, 1)
        self.assertIn("FAIL research/matrix.md:1: src/net/server.cpp:Accept@ cites a tracked file but "
                      "does not parse as path:Symbol or path:Symbol@text", out)
        self.assertIn("src/net/server.cpp:12: cites a tracked file but does not parse", out)
        self.assertNotIn("gone.cpp", out)  # not a tracked file: not a citation of one
        self.assertIn("2 failure(s)", out)

    def test_fix_lines_rewrites_each_citation_by_symbol_and_keeps_the_rest(self) -> None:
        self.write_server()
        self.write("research/matrix.md", self.MATRIX + "`src/net/server.cpp:2:Accept` again, `src/net/x.cpp:1:Nope`\n")
        self.write("src/net/server.cpp", "// a\n// b\n// c\nvoid Server::Accept() {}\n// d\nvoid Server::Reject() {}\n")
        code, out = self.run_cli("check", "--pathspec", "research/matrix.md", "--strict-lines", "--fix-lines")
        self.assertEqual(code, 1, out)  # x.cpp is not tracked: nothing can rewrite it
        self.assertIn("REWROTE research/matrix.md:3: src/net/server.cpp:2:Accept -> src/net/server.cpp:Accept", out)
        self.assertIn("src/net/server.cpp:1-3:Server::Reject -> src/net/server.cpp:Server::Reject", out)
        self.assertIn("REWROTE research/matrix.md:5: src/net/server.cpp:2:Accept -> src/net/server.cpp:Accept", out)
        self.assertIn("src/net/x.cpp:1:Nope is not a tracked file", out)
        self.assertIn("1 failure(s)", out)
        text = (self.root / "research/matrix.md").read_text(encoding="utf-8")
        self.assertIn("| accept | `src/net/server.cpp:Accept` |", text)
        self.assertTrue(text.endswith("`src/net/x.cpp:1:Nope`\n"), "the rest of the record is kept")
        # Rewritten once, nothing moves it again.
        self.write("src/net/server.cpp", "// e\n" * 9 + (self.root / "src/net/server.cpp").read_text())
        code, out = self.run_cli("check", "--pathspec", "research/matrix.md", "--strict-lines", "--fix-lines")
        self.assertNotIn("REWROTE", out)
        self.assertIn("4 reference(s) in 1 record(s), 1 failure(s)", out)

    def test_fix_lines_keeps_the_cited_line_and_never_guesses(self) -> None:
        # A call cited by line keeps naming that call, told apart by a text of its own line.
        self.write("tools/y.nut", 'local b = kernel("bayes-update", {prior = "jeffreys"});\n'
                                  'local p = kernel("pert-monte-carlo", b);\nfunction kernel(id, x) {}\n'
                                  "local acc = AIAccounting();\nlocal acc = AIAccounting();\n"
                                  "AICompany.SetLoanAmount(AICompany.GetMaxLoanAmount());\n"
                                  "AICompany.SetLoanAmount(loan_before);\n")
        self.write("tools/x.rs", "x\nAccept();\nx\nx\nx\nAccept(1);\npub fn portfolio() {}\n")
        self.write("research/matrix.md",
                   "`tools/y.nut:1:kernel` `tools/y.nut:2:kernel` `tools/y.nut:3:kernel` "
                   "`tools/y.nut:6:SetLoanAmount` `tools/y.nut:4:AIAccounting` "
                   "`tools/x.rs:1:portfolio` `tools/x.rs:4:Accept`\n")
        code, out = self.run_cli("check", "--pathspec", "research/matrix.md", "--strict-lines", "--fix-lines")
        self.assertEqual(code, 1, out)
        text = (self.root / "research/matrix.md").read_text(encoding="utf-8")
        self.assertIn("`tools/y.nut:kernel@bayes-update`", text)       # a string literal first
        self.assertIn("`tools/y.nut:kernel@pert-monte-carlo`", text)
        self.assertIn("`tools/y.nut:kernel`", text)                    # its one declaration
        self.assertIn("`tools/y.nut:SetLoanAmount@AICompany.GetMaxLoanAmount`", text)
        self.assertIn("`tools/x.rs:portfolio`", text)                  # moved: its only line
        # Two identical lines, and two calls with no declaration: left for a person.
        self.assertIn("`tools/y.nut:4:AIAccounting`", text)
        self.assertIn("`tools/x.rs:4:Accept`", text)
        self.assertIn("2 failure(s)", out)
        _, out = self.run_cli("locate", "--pathspec", "research/matrix.md")
        self.assertIn("tools/y.nut:kernel@bayes-update -> tools/y.nut:1", out)
        self.assertIn("tools/y.nut:kernel -> tools/y.nut:3", out)
        self.assertNotIn("AIAccounting", out)  # a line citation is not located
        self.assertTrue(refs.declares("json ResourceMcpStatus()", "ResourceMcpStatus"))
        self.assertFalse(refs.declares("\tResourceMcpStatus();", "ResourceMcpStatus"))
        self.assertFalse(refs.declares("int x = Foo(1);", "Foo"))
        self.assertTrue(refs.declares("const auto RESOURCES = std::to_array<Entry>({", "RESOURCES"))
        self.assertFalse(refs.declares("for (const auto &r : RESOURCES) {", "RESOURCES"))
        self.assertTrue(refs.declares("pub struct Sinks {", "Sinks"))
        self.assertFalse(refs.declares("impl Sinks {", "Sinks"))
        self.assertEqual(refs.needles('let x = f("ab", "abc", self.k, Tcp, do_it);', "f"),
                         ["abc", "self.k", "do_it", "Tcp"])

    def test_fix_lines_needs_records_not_files(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.run_cli("check", "--file", "research/notes.md", "--fix-lines")

    def test_anchored_label_and_moved_edge_cases(self) -> None:
        repo = refs.Repo.load(self.root)
        plain = refs.Ref("r.md", 1, "src/net/server.cpp", None, "file", (3, 3), None)
        self.assertEqual(plain.label(), "src/net/server.cpp:3")
        self.assertIsNone(refs.moved(repo, plain), "a bare line has nothing to follow")
        self.assertIsNone(refs.symbolic(repo, plain), "nor a symbol to cite")
        gone = refs.Ref("r.md", 1, "src/net/gone.cpp", None, "file", (1, 1), "Accept")
        self.assertIsNone(refs.moved(repo, gone))
        self.assertIsNone(refs.symbolic(repo, gone))
        self.assertIsNone(refs.line_range(None))
        self.assertEqual(refs.line_range("4-9"), (4, 9))
        self.assertEqual(refs.resolve(repo, refs.Ref("r.md", 1, "src/net/server.cpp", "()", "file")), [])
        needle = refs.Ref("r.md", 1, "src/net/server.cpp", "Accept", "file", needle="void")
        self.assertEqual(needle.label(), "src/net/server.cpp:Accept@void")

    def test_coverage_names_files_no_record_tracks_and_ignores_umbrellas(self) -> None:
        self.write(".ai/repo/umbrella/README.md", "---\nid: u\ntracks:\n  - 'src/**'\n---\n")
        code, out = self.run_cli("coverage", "src/", "--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["files"], 2)
        self.assertEqual(data["uncovered"], ["src/core/pool.hpp"])
        self.assertEqual(data["records"]["src/net/server.cpp"], [".ai/repo/map/README.md"])
        code, out = self.run_cli("coverage", "src", "--strict")
        self.assertEqual(code, 1)
        self.assertIn("UNCOVERED src/core/ 1: pool.hpp", out)
        self.assertIn("1/2 file(s)", out)

    def test_glob_subset(self) -> None:
        rx = refs.glob_regex(":(glob)src/*_cmd.cpp")
        self.assertTrue(rx.match("src/road_cmd.cpp"))
        self.assertFalse(rx.match("src/sub/road_cmd.cpp"))
        self.assertTrue(refs.glob_regex("src/**").match("src/a/b/c.h"))
        self.assertTrue(refs.glob_regex("src/**/x.h").match("src/x.h"))


if __name__ == "__main__":
    unittest.main()
