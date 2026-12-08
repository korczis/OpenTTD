#!/usr/bin/env python3
"""merge_regions: the git merge driver for documents that hold derived text.

    python3 -B tools/surfaces/merge_regions.py <base> <ours> <theirs> <path> [<marker-size>]
    python3 -B tools/surfaces/merge_regions.py --install [--repo <dir>] [--quiet]

Two branches that each regenerate a region (a count, a table, a chart between
`<!-- name:begin ... -->` and `<!-- name:end ... -->` markers) or each move a line a capability
matrix cites as `path:123:Symbol` conflict on text no person wrote: the right answer is in neither
side and comes from running the generators on the merged tree. Git calls this driver with the
base, ours and theirs of one file (`.gitattributes`: `*.md merge=surfaces`); it

1. compares the three without what is derived: every region's body is set aside (the markers
   stay), and a citation compares without what only names its line (`path:123:Symbol` and
   `path:Symbol@text` both as `path:Symbol`). Ours' legacy citations are first rewritten into the
   line-free form by `tools/knowledge/refs.py` against the work tree, which holds ours' code;
2. merges the rest with `git merge-file` (the clone's `merge.conflictStyle` honoured), so prose
   and hand-written cells merge, or conflict, exactly as git's own text merge would;
3. puts each region's body back by a three-way rule: theirs' when ours left it as base had it,
   else ours'; a region only one side has keeps that side's body; and writes each citation line in
   its full form, theirs' where theirs changed the line, else ours'. No other byte is touched.

A body taken this way may still be stale, because the merged tree does not exist yet while git
runs the driver: `tools/surfaces/surfaces check` (the commit hook, `tools/gate.sh change`, CI)
refuses it until `tools/surfaces/surfaces sync`, and the driver says so. Markers that do not pair
up (unbalanced, nested) in any of the three turn the normalization off: the file is merged as
plain text, so a broken marker can never cost a line of prose.

Exit 0 when the merge is clean, 1 when conflict markers are left (in prose only), 2 on a usage
error. `--install` declares the driver in this clone's config and adds `*.md merge=surfaces` to the
clone's `info/attributes`, which every worktree shares: git takes a path's attributes from ours,
so a branch whose tree predates `.gitattributes` gets the driver from its first merge too. It
copies this file and refs.py beside the clone's config, and the declared command runs the work
tree's own copy when the branch has one, else that installed copy. Idempotent; run by the clone's
owner once (`tools/surfaces/surfaces sync` reminds a clone without it, `refresh-branch` runs it).
Generic: nothing here names this repository.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAME = "surfaces"
ATTRIBUTE = f"*.md merge={NAME}"
# A marker line: `<!-- surfaces:begin facts ... -->` or any tool's `<!-- tool:begin ... -->`.
MARKER = re.compile(r"^\s*<!--\s*(?:surfaces:(?P<sv>begin|end)\s+(?P<kind>[A-Za-z0-9-]+)"
                    r"|(?P<tool>[A-Za-z0-9_-]+):(?P<tv>begin|end))\b.*-->\s*$")
# `path:Symbol@text`: the text only tells the symbol's line apart, so a merge compares without it.
NEEDLE = re.compile(r"`([A-Za-z0-9_.][A-Za-z0-9_.-]*/[A-Za-z0-9_./-]*):"
                    r"([A-Za-z_~][A-Za-z0-9_:~<>,* ]*(?:\(\))?)@[^`\n]+`")
LEGACY = re.compile(r"`([A-Za-z0-9_.][A-Za-z0-9_./-]*):[0-9]+(?:-[0-9]+)?:"
                    r"([A-Za-z_~][A-Za-z0-9_:~]*(?:\(\))?)`")


class Malformed(ValueError):
    """Region markers that do not pair up."""


def marker(line: str) -> tuple[str, str] | None:
    """(name, begin|end) of a marker line, else None."""
    m = MARKER.match(line)
    if not m:
        return None
    if m.group("sv"):
        return f"surfaces:{m.group('kind')}", m.group("sv")
    return m.group("tool"), m.group("tv")


def split(text: str) -> tuple[str, dict[tuple[str, int], str]]:
    """The text with every region body set aside, and the bodies by (begin line, occurrence)."""
    out: list[str] = []
    bodies: dict[tuple[str, int], str] = {}
    seen: dict[str, int] = {}
    open_: tuple[str, str] | None = None  # (name, begin line)
    body: list[str] = []
    for line in text.splitlines(keepends=True):
        mk = marker(line)
        if open_ is None:
            if mk and mk[1] == "end":
                raise Malformed(f"an end marker with no begin: {line.strip()}")
            if mk:
                open_ = (mk[0], line.strip())
                body = []
            out.append(line)
            continue
        if mk is None:
            body.append(line)
            continue
        if mk[1] == "begin" or mk[0] != open_[0]:
            raise Malformed(f"{line.strip()} inside the region {open_[1]}")
        n = seen.get(open_[1], 0)
        seen[open_[1]] = n + 1
        bodies[(open_[1], n)] = "".join(body)
        out.append(line)
        open_ = None
    if open_ is not None:
        raise Malformed(f"a region that never ends: {open_[1]}")
    return "".join(out), bodies


def body_for(key: tuple[str, int], base: dict, ours: dict, theirs: dict) -> str:
    """Three-way per region: theirs' body where ours left it as base had it, else ours'."""
    if key not in ours:
        return theirs.get(key, "")
    if key in theirs and ours[key] == base.get(key):
        return theirs[key]
    return ours[key]


def restore(text: str, base: dict, ours: dict, theirs: dict) -> str:
    """Put a body back between each begin marker and the end marker that follows it at once."""
    lines = text.splitlines(keepends=True)
    out: list[str] = []
    seen: dict[str, int] = {}
    for i, line in enumerate(lines):
        out.append(line)
        mk = marker(line)
        nxt = marker(lines[i + 1]) if i + 1 < len(lines) else None
        if mk and mk[1] == "begin" and nxt == (mk[0], "end"):
            key = line.strip()
            n = seen.get(key, 0)
            seen[key] = n + 1
            out.append(body_for((key, n), base, ours, theirs))
    return "".join(out)


def load_refs(root: Path):
    """refs.py of the work tree (ours' tools), else the copy installed beside this file; None
    when neither can migrate a citation (then citations only lose their numbers)."""
    for candidate in (root / "tools/knowledge/refs.py", HERE / "refs.py"):
        if not candidate.is_file():
            continue
        spec = importlib.util.spec_from_file_location("merge_regions_refs", candidate)
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        try:
            spec.loader.exec_module(module)
        except Exception:  # an old or broken refs.py: fall back to stripping numbers
            continue
        if hasattr(module, "symbolic"):
            return module
    return None


def strip_numbers(text: str) -> str:
    return LEGACY.sub(lambda m: f"`{m.group(1)}:{m.group(2)}`", text)


def migrate(text: str, path: str, root: Path) -> str:
    """Ours' legacy citations rewritten into the line-free form naming the same line (refs'
    `symbolic`, judged against the work tree), the rest only stripped of their numbers."""
    if not LEGACY.search(text):
        return text
    refs = load_refs(root)
    if refs is not None:
        try:
            repo = refs.Repo.load(root)
            lines = text.split("\n")
            for ref in refs.scan(repo, path, text):
                new = refs.symbolic(repo, ref)
                if new is not None:
                    lines[ref.line - 1] = lines[ref.line - 1].replace(
                        f"`{ref.raw}`", f"`{new.label()}`", 1)
            text = "\n".join(lines)
        except Exception as exc:  # never fail a merge over a migration
            print(f"merge-driver: {path}: citations not migrated ({exc})", file=sys.stderr)
    return strip_numbers(text)


def conflict_style(root: Path) -> list[str]:
    style = subprocess.run(["git", "-C", str(root), "config", "merge.conflictStyle"],
                           capture_output=True, text=True).stdout.strip()
    return {"diff3": ["--diff3"], "zdiff3": ["--zdiff3"]}.get(style, [])


def merge_file(ours: str, base: str, theirs: str, marker_size: int, root: Path) -> tuple[int, str]:
    """git merge-file of three texts: (conflicts, merged text)."""
    with tempfile.TemporaryDirectory(prefix="merge-regions.") as tmp:
        paths = []
        for name, text in (("ours", ours), ("base", base), ("theirs", theirs)):
            p = Path(tmp) / name
            p.write_text(text, encoding="utf-8")
            paths.append(str(p))
        r = subprocess.run(["git", "merge-file", "-p", f"--marker-size={marker_size}",
                            *conflict_style(root), "-L", "ours", "-L", "base", "-L", "theirs",
                            *paths], capture_output=True, text=True)
    if r.returncode < 0 or r.returncode > 127:
        raise RuntimeError(f"git merge-file failed: {r.stderr.strip()}")
    return r.returncode, r.stdout


def merge(base: str, ours: str, theirs: str, path: str, root: Path,
          marker_size: int = 7) -> tuple[int, str, str]:
    """(conflicts, merged text, note for the person merging).

    The three are compared in their normal form (`normal`: no line numbers, no `@text`), so a row
    one side changed only by renumbering or rewriting its citations is that side unchanged, and the
    other side's edit of the row is taken. Each merged line is then written in its full form
    (`full_forms`): theirs' where theirs changed that line, else ours' as `migrate` rewrote it."""
    migrated = migrate(ours, path, root)
    normal_base, normal_ours, normal_theirs = normal(base), normal(migrated), normal(theirs)
    try:
        parts = [split(t) for t in (normal_base, normal_ours, normal_theirs)]
    except Malformed as exc:
        conflicts, text = merge_file(normal_ours, normal_base, normal_theirs, marker_size, root)
        note = f"{path}: region markers do not pair up ({exc}); merged as plain text"
    else:
        (nb, bb), (no, bo), (nt, bt) = parts
        conflicts, text = merge_file(no, nb, nt, marker_size, root)
        text = restore(text, bb, bo, bt)
        changed = any(bo.get(k) != bt.get(k) for k in set(bo) | set(bt))
        note = (f"{path}: derived regions taken by rule; run tools/surfaces/surfaces sync before "
                f"committing" if changed else "")
    return conflicts, full_forms(text, migrated, base, theirs), note


def normal(text: str) -> str:
    """Citations without what only names their line: the number of a legacy `path:N:Symbol` and
    the `@text` of a `path:Symbol@text`."""
    return NEEDLE.sub(lambda m: f"`{m.group(1)}:{m.group(2)}`", strip_numbers(text))


def full_forms(text: str, ours: str, base: str, theirs: str) -> str:
    """Each merged line in its full form: theirs' where theirs changed that line, else ours'.
    Ours' lines carry no line number (`migrate`), and a theirs' line that still carries one does
    not replace ours' line-free form of it: an older branch merged into a migrated one keeps the
    migrated row. A line whose normal form no side writes differently stays as it is."""
    forms: dict[str, str] = {}
    for line in ours.split("\n"):
        forms.setdefault(normal(line), line)
    unchanged = set(base.split("\n"))
    for line in theirs.split("\n"):
        if line not in unchanged and (normal(line) not in forms or not LEGACY.search(line)):
            forms[normal(line)] = line
    return "\n".join(forms.get(line, line) for line in text.split("\n"))


def run_driver(base: str, ours: str, theirs: str, path: str, marker_size: str, root: Path) -> int:
    read = lambda p: Path(p).read_text(encoding="utf-8")  # noqa: E731
    conflicts, text, note = merge(read(base), read(ours), read(theirs), path, root,
                                  int(marker_size or 7))
    Path(ours).write_text(text, encoding="utf-8")
    if note:
        print(f"merge-driver: {note}", file=sys.stderr)
    return 1 if conflicts else 0


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def installed(root: Path) -> bool:
    """Is the driver declared in this clone, config and attribute both?"""
    common = Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir"))
    attributes = common / "info" / "attributes"
    declared = subprocess.run(["git", "-C", str(root), "config", "--local", f"merge.{NAME}.driver"],
                              capture_output=True, text=True).returncode == 0
    return declared and attributes.is_file() and ATTRIBUTE in attributes.read_text().splitlines()


def install(root: Path, quiet: bool = False) -> bool:
    """Declare the driver in the clone; True when anything changed."""
    common = Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir"))
    home = common / "surfaces-merge"
    home.mkdir(exist_ok=True)
    changed = False
    for src in (HERE / "merge_regions.py", HERE.parent / "knowledge/refs.py"):
        dst = home / src.name
        if src.is_file() and (not dst.is_file() or dst.read_bytes() != src.read_bytes()):
            shutil.copyfile(src, dst)
            changed = True
    command = ('d=tools/surfaces/merge_regions.py; [ -f "$d" ] || '
               f'd="{home / "merge_regions.py"}"; exec python3 -B "$d" %O %A %B %P %L')
    wanted = {f"merge.{NAME}.name": "derived regions and line-free citations "
                                    "(tools/surfaces/merge_regions.py)",
              f"merge.{NAME}.driver": command}
    for key, value in wanted.items():
        have = subprocess.run(["git", "-C", str(root), "config", "--local", key],
                              capture_output=True, text=True).stdout.strip()
        if have != value:
            git(root, "config", "--local", key, value)
            changed = True
    attributes = common / "info" / "attributes"
    attributes.parent.mkdir(exist_ok=True)
    lines = attributes.read_text(encoding="utf-8").splitlines() if attributes.is_file() else []
    if ATTRIBUTE not in lines:
        attributes.write_text("\n".join(lines + [ATTRIBUTE]) + "\n", encoding="utf-8")
        changed = True
    if changed or not quiet:
        state = "installed" if changed else "already installed"
        print(f"merge-driver: {state} in {common} ({ATTRIBUTE})")
    return changed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="merge_regions", description=__doc__.split("\n\n")[0])
    ap.add_argument("--install", action="store_true", help="declare the driver in this clone")
    ap.add_argument("--repo", default=".", help="the clone to install into (default: the cwd)")
    ap.add_argument("--quiet", action="store_true", help="print only when --install changed something")
    ap.add_argument("files", nargs="*", help="<base> <ours> <theirs> <path> [<marker-size>]")
    args = ap.parse_args(argv)
    if args.install:
        if args.files:
            ap.error("--install takes no files")
        install(Path(args.repo).resolve(), args.quiet)
        return 0
    if len(args.files) not in (4, 5):
        ap.error("git passes <base> <ours> <theirs> <path> [<marker-size>]")
    base, ours, theirs, path, *size = args.files
    return run_driver(base, ours, theirs, path, size[0] if size else "", Path.cwd())


if __name__ == "__main__":
    sys.exit(main())
