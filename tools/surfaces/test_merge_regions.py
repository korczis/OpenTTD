"""tools/surfaces/merge_regions.py: derived regions and line-only citation moves merge without markers.

Every path runs here: the three-way rule per region, a prose conflict that still conflicts (and only
in prose), markers that do not pair up (merged as plain text, nothing lost), legacy `path:N:Symbol`
citations compared without their numbers (and ours rewritten by refs.py when the work tree has it),
`--install` (idempotent, `info/attributes` for branches that predate `.gitattributes`, the installed
copy used where a branch has none), and real `git merge` runs in scratch repositories.
Run: python3 -m unittest tools/surfaces/test_merge_regions.py
"""
import contextlib
import importlib.util
import io
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("merge_regions", HERE / "merge_regions.py")
mr = importlib.util.module_from_spec(spec)
sys.modules["merge_regions"] = mr
spec.loader.exec_module(mr)
REFS = HERE.parent / "knowledge/refs.py"

ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
           GIT_COMMITTER_EMAIL="t@t", GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")


def git(cwd, *args, check=True):
    return subprocess.run(["git", *args], cwd=cwd, env=ENV, check=check, capture_output=True, text=True)


def doc(count: str, prose: str = "Prose.", chart: str = "pie 1") -> str:
    return (f"# Doc\n\n{prose}\n\n<!-- surfaces:begin facts -->\n| n |\n|---|\n| {count} |\n"
            f"<!-- surfaces:end facts -->\n\nMiddle.\n\n<!-- atlas:begin -->\n{chart}\n<!-- atlas:end -->\n"
            f"\nEnd.\n")


class Hermetic(unittest.TestCase):
    """No global or system git configuration (a person's merge.conflictStyle) reaches a test."""

    def setUp(self):
        patcher = mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": "/dev/null",
                                               "GIT_CONFIG_SYSTEM": "/dev/null"})
        patcher.start()
        self.addCleanup(patcher.stop)


class Regions(Hermetic):
    def setUp(self):
        super().setUp()
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        git(self.tmp, "init", "-q", "-b", "main")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def merge(self, base, ours, theirs, path="README.md"):
        return mr.merge(base, ours, theirs, path, self.tmp)

    def test_two_regenerated_regions_merge_clean_by_the_three_way_rule(self):
        base = doc("43")
        conflicts, text, note = self.merge(base, doc("44"), doc("45", chart="pie 2"))
        self.assertEqual(conflicts, 0)
        self.assertIn("| 44 |", text)          # both changed it: ours, stale until the sync
        self.assertIn("pie 2", text)           # only theirs changed it: theirs
        self.assertNotIn("<<<<<<<", text)
        self.assertIn("run tools/surfaces/surfaces sync", note)
        # Both sides wrote the same number: clean, nothing to note, and the sync still recounts.
        conflicts, text, note = self.merge(base, doc("44"), doc("44"))
        self.assertEqual((conflicts, note), (0, ""))
        self.assertIn("| 44 |", text)

    def test_a_prose_conflict_still_conflicts_and_only_in_prose(self):
        conflicts, text, _ = self.merge(doc("1"), doc("2", prose="Ours."), doc("3", prose="Theirs."))
        self.assertEqual(conflicts, 1)
        self.assertIn("<<<<<<< ours\nOurs.\n=======\nTheirs.\n>>>>>>> theirs\n", text)
        self.assertEqual(text.count("<<<<<<<"), 1)
        self.assertIn("| 2 |", text)

    def test_a_region_only_one_side_has_keeps_that_sides_body(self):
        base = "# Doc\n\nA.\n\nB.\n\nC.\n"
        theirs = base + "\n<!-- surfaces:begin toc -->\n- one\n<!-- surfaces:end toc -->\n"
        ours = "# Doc\n\nA, edited.\n\nB.\n\nC.\n"
        conflicts, text, _ = self.merge(base, ours, theirs)
        self.assertEqual(conflicts, 0)
        self.assertEqual(text, ours + "\n<!-- surfaces:begin toc -->\n- one\n<!-- surfaces:end toc -->\n")
        # A region renamed on one side (its begin line changed) is a change of prose, merged as such.
        renamed = theirs.replace("toc -->\n- one", "toc depth=2 -->\n- one")
        conflicts, text, _ = self.merge(theirs, theirs, renamed)
        self.assertEqual(conflicts, 0)
        self.assertIn("<!-- surfaces:begin toc depth=2 -->\n- one\n", text)
        # Deleted on one side and untouched on the other: deleted.
        conflicts, text, _ = self.merge(theirs, theirs, base)
        self.assertEqual((conflicts, text), (0, base))

    def test_markers_that_do_not_pair_up_merge_as_plain_text(self):
        broken = {
            "an end with no begin": "x\n<!-- surfaces:end facts -->\n",
            "a nested begin": "<!-- surfaces:begin a -->\n<!-- surfaces:begin b -->\n",
            "a mismatched end": "<!-- atlas:begin -->\n<!-- scoreboard:end -->\n",
            "a region that never ends": "<!-- atlas:begin -->\nbody\n",
        }
        for what, text in broken.items():
            with self.subTest(what):
                with self.assertRaises(mr.Malformed):
                    mr.split(text)
        base = "Top.\n<!-- atlas:begin -->\n1\n"
        conflicts, text, note = self.merge(base, "Top, ours.\n<!-- atlas:begin -->\n1\n",
                                           "Top.\n<!-- atlas:begin -->\n2\n")
        self.assertEqual(conflicts, 0)
        self.assertEqual(text, "Top, ours.\n<!-- atlas:begin -->\n2\n")  # every line kept
        self.assertIn("region markers do not pair up", note)
        # A marker named in prose (inline, not a line of its own) is not a marker.
        self.assertIsNone(mr.marker("The `<!-- name:begin -->` markers delimit a region."))

    def test_a_citation_that_only_moved_its_line_merges_clean(self):
        mid = "| kept | b |\n"
        base = "| row | `src/x.cpp:10:Foo` and `src/y.cpp:3:Bar` |\n" + mid + "| other | a |\n"
        ours = "| row | `src/x.cpp:12:Foo` and `src/y.cpp:3:Bar` |\n" + mid + "| other | a, edited |\n"
        theirs = "| row | `src/x.cpp:Foo` and `src/y.cpp:Bar@baz` |\n" + mid + "| other | a |\n"
        conflicts, text, _ = self.merge(base, ours, theirs, "research/matrix.md")
        self.assertEqual(conflicts, 0)
        self.assertEqual(text, "| row | `src/x.cpp:Foo` and `src/y.cpp:Bar@baz` |\n" + mid
                         + "| other | a, edited |\n")
        # Ours edited the row; theirs only rewrote its citations: ours' edit is the change.
        ours = "| row | `src/x.cpp:12:Foo` and `src/y.cpp:3:Bar`, and `src/z.cpp:Baz@q` |\n" + mid + "| other | a |\n"
        conflicts, text, _ = self.merge(base, ours, theirs, "research/matrix.md")
        self.assertEqual(conflicts, 0)
        self.assertIn("| row | `src/x.cpp:Foo` and `src/y.cpp:Bar`, and `src/z.cpp:Baz@q` |", text)
        # The other way round: a migrated branch merges an older one that only renumbered.
        migrated = "| row | `src/x.cpp:Foo` and `src/y.cpp:Bar@baz` |\n" + mid + "| other | a |\n"
        older = "| row | `src/x.cpp:14:Foo` and `src/y.cpp:9:Bar` |\n" + mid + "| other | b |\n"
        conflicts, text, _ = self.merge(base, migrated, older, "research/matrix.md")
        self.assertEqual((conflicts, text), (0, migrated.replace("| a |", "| b |")))
        # A substantive edit of the same row on both sides is still a conflict.
        theirs = "| row | `src/x.cpp:Foo` and `src/y.cpp:Bar@baz`, renamed |\n" + mid + "| other | a |\n"
        conflicts, text, _ = self.merge(base, ours, theirs, "research/matrix.md")
        self.assertEqual(conflicts, 1)
        self.assertIn("=======\n| row | `src/x.cpp:Foo` and `src/y.cpp:Bar@baz`, renamed |", text)

    def write(self, path, text):
        p = self.tmp / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def test_ours_is_rewritten_by_the_work_trees_refs_naming_the_same_line(self):
        self.write("tools/knowledge/refs.py", REFS.read_text())
        self.write("src/y.nut", 'a = kernel("bayes-update");\nb = kernel("pert");\nfunction F() {}\n')
        git(self.tmp, "add", "-A")
        base = "| r | `src/y.nut:1:kernel` `src/y.nut:3:F` |\n"
        ours = "| r | `src/y.nut:2:kernel` `src/y.nut:3:F` |\n"   # a person re-pointed the row
        conflicts, text, _ = self.merge(base, ours, base, "research/matrix.md")
        self.assertEqual(conflicts, 0)
        self.assertEqual(text, "| r | `src/y.nut:kernel@pert` `src/y.nut:F` |\n")
        # Theirs already rewrote the row its own way (an older branch meets a migrated master):
        # ours only renumbered it, so theirs' row stands, whatever text ours would have chosen.
        theirs = "| r | `src/y.nut:kernel@b = kernel` `src/y.nut:F` |\n"
        conflicts, text, _ = self.merge(base, ours, theirs, "research/matrix.md")
        self.assertEqual((conflicts, text), (0, theirs))
        # No refs.py with a rewrite in the work tree nor beside the driver: numbers are only dropped.
        self.write("tools/knowledge/refs.py", "raise ImportError('an old tree')\n")
        with mock.patch.object(mr, "HERE", self.tmp / "nowhere"):
            self.assertIsNone(mr.load_refs(self.tmp))
            conflicts, text, _ = self.merge(base, ours, base, "research/matrix.md")
        self.assertEqual(text, "| r | `src/y.nut:kernel` `src/y.nut:F` |\n")
        # A refs.py that fails while rewriting never fails the merge.
        self.write("tools/knowledge/refs.py",
                   "def symbolic(repo, ref):\n    pass\nclass Repo:\n    @staticmethod\n"
                   "    def load(root):\n        raise OSError('no index')\n")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            _, text, _ = self.merge(base, ours, base, "research/matrix.md")
        self.assertIn("research/matrix.md: citations not migrated (no index)", err.getvalue())
        self.assertEqual(text, "| r | `src/y.nut:kernel` `src/y.nut:F` |\n")

    def test_merge_file_failure_and_conflict_style(self):
        git(self.tmp, "config", "merge.conflictStyle", "zdiff3")
        self.assertEqual(mr.conflict_style(self.tmp), ["--zdiff3"])
        conflicts, text, _ = self.merge("a\n", "b\n", "c\n", "x.md")
        self.assertIn("||||||| base\na\n", text)
        failed = subprocess.CompletedProcess([], 255, "", "boom")
        with mock.patch.object(mr.subprocess, "run", return_value=failed), \
                self.assertRaisesRegex(RuntimeError, "git merge-file failed: boom"):
            mr.merge_file("a", "b", "c", 7, self.tmp)

    def test_the_driver_entry_point(self):
        for name, text in (("O", doc("1")), ("A", doc("2")), ("B", doc("3", prose="Theirs."))):
            self.write(name, text)
        err = io.StringIO()
        with contextlib.redirect_stderr(err), mock.patch.object(mr.Path, "cwd", return_value=self.tmp):
            code = mr.main([str(self.tmp / "O"), str(self.tmp / "A"), str(self.tmp / "B"), "README.md", "7"])
        self.assertEqual(code, 0)
        self.assertEqual((self.tmp / "A").read_text(), doc("2", prose="Theirs."))
        self.assertIn("merge-driver: README.md: derived regions taken by rule", err.getvalue())
        self.write("A", doc("2", prose="Ours."))
        with contextlib.redirect_stderr(io.StringIO()), mock.patch.object(mr.Path, "cwd", return_value=self.tmp):
            code = mr.main([str(self.tmp / "O"), str(self.tmp / "A"), str(self.tmp / "B"), "README.md"])
        self.assertEqual(code, 1)
        for argv in (["--install", "x"], ["a", "b"]):
            with self.subTest(argv), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                mr.main(argv)


class InGit(Hermetic):
    """The driver as git runs it: declared by --install, called by `git merge`."""

    def setUp(self):
        super().setUp()
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.work = self.tmp / "work"
        self.work.mkdir()
        git(self.work, "init", "-q", "-b", "master")
        self.put("README.md", doc("1"))
        git(self.work, "add", "-A")
        git(self.work, "commit", "-q", "-m", "base: no .gitattributes, no driver")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def put(self, path, text):
        p = self.work / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def branch(self, name, readme, start="master"):
        git(self.work, "checkout", "-q", "-b", name, start)
        self.put("README.md", readme)
        git(self.work, "commit", "-q", "-am", name)
        git(self.work, "checkout", "-q", "master")

    def test_install_is_idempotent_and_reaches_branches_older_than_gitattributes(self):
        self.branch("old", doc("2", prose="Old branch."))
        # master gains the driver: the tracked attribute and the tools.
        self.put(".gitattributes", "*.md merge=surfaces\n")
        self.put("tools/surfaces/merge_regions.py", (HERE / "merge_regions.py").read_text())
        self.put("README.md", doc("3"))
        git(self.work, "add", "-A")
        git(self.work, "commit", "-q", "-m", "master: the driver")
        # Not declared yet: a plain text merge conflicts in the region.
        git(self.work, "checkout", "-q", "old")
        self.assertNotEqual(git(self.work, "merge", "-q", "master", check=False).returncode, 0)
        git(self.work, "merge", "--abort")
        self.assertFalse(mr.installed(self.work))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertTrue(mr.install(self.work))
            self.assertFalse(mr.install(self.work, quiet=True))
            mr.main(["--install", "--repo", str(self.work)])
        self.assertTrue(mr.installed(self.work))
        self.assertEqual(out.getvalue().count("merge-driver: installed in"), 1)
        self.assertIn("merge-driver: already installed in", out.getvalue())
        attributes = pathlib.Path(git(self.work, "rev-parse", "--git-common-dir").stdout.strip())
        self.assertEqual((self.work / attributes / "info/attributes").read_text().count("merge=surfaces"), 1)
        # The old branch has neither .gitattributes nor the driver in its tree: info/attributes and
        # the installed copy carry it, and the merge is clean, prose from both sides kept.
        r = git(self.work, "merge", "-q", "--no-edit", "master", check=False)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        text = (self.work / "README.md").read_text()
        self.assertIn("Old branch.", text)
        self.assertNotIn("<<<<<<<", text)
        self.assertIn("derived regions taken by rule", r.stderr)

    def test_a_prose_conflict_is_still_reported_by_git(self):
        with contextlib.redirect_stdout(io.StringIO()):
            mr.install(self.work, quiet=True)
        self.branch("a", doc("2", prose="A."))
        self.branch("b", doc("3", prose="B."))
        git(self.work, "checkout", "-q", "b")
        r = git(self.work, "merge", "-q", "a", check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(git(self.work, "diff", "--name-only", "--diff-filter=U").stdout.split(), ["README.md"])
        text = (self.work / "README.md").read_text()
        self.assertEqual(text.count("<<<<<<<"), 1)
        self.assertIn("| 3 |", text)


if __name__ == "__main__":
    unittest.main()
