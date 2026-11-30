"""Make a patch of this worktree's changes that applies to the CURRENT working copy of main.

Run from the worktree root:  python <this file> <name>
Writes <worktree>/<name>.patch and prints one line per file. Exit code: 0 = patch ready, 1 = conflicts to resolve.

For every changed file it takes three versions:
  base   = the file when the worktree started (HEAD of the worktree, or .patch-work/base/<file> for files that
           are not in git, e.g. an ignored PLAN.md copied from main)
  ours   = the file in the worktree now
  theirs = the file in main's working copy now (with other agents' and the user's uncommitted changes)
and makes final = ours + (theirs - base) with `git merge-file`. The patch is diff(theirs -> final), built in a
scratch git repo, so it has correct headers for new and deleted files. Main is only read, never written.

Conflicts: the merged file with <<<<<<< markers goes to .patch-work/conflicts/<file>. Write the resolved file to
.patch-work/resolved/<file> and run again; it is used only while main's file is unchanged (sha in <file>.theirs).
"""

import hashlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

WORK = ".patch-work"


def git(*args: str, cwd: Path, check: bool = True) -> subprocess.CompletedProcess:
    """Run git with no line-ending conversion, return the completed process (stdout as bytes)."""
    return subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "core.safecrlf=false", *args],
                          cwd=cwd, capture_output=True, check=check)


def read(path: Path) -> bytes | None:
    """File bytes, or None if it does not exist."""
    return path.read_bytes() if path.is_file() else None


def lf(b: bytes | None) -> bytes | None:
    """Same text with LF line endings (merge and compare without CRLF noise)."""
    return None if b is None else b.replace(b"\r\n", b"\n")


def changed_files(wt: Path, name: str) -> list[str]:
    """Paths changed in the worktree since its HEAD: modified, deleted, untracked (not ignored), and every file
    with a base copy in .patch-work/base/ (main-only files, often ignored by git, edited here)."""
    out = git("status", "--porcelain", "-uall", "--no-renames", "-z", cwd=wt).stdout.decode("utf-8")
    paths = {entry[3:] for entry in out.split("\0") if entry}
    base = wt / WORK / "base"
    paths |= {f.relative_to(base).as_posix() for f in base.rglob("*") if f.is_file()}
    return sorted(p for p in paths if not p.startswith(WORK + "/") and p != f"{name}.patch")


def main_root(wt: Path) -> Path:
    """The main working copy: the first entry of `git worktree list`."""
    first = git("worktree", "list", "--porcelain", cwd=wt).stdout.decode("utf-8").splitlines()[0]
    return Path(first.removeprefix("worktree "))


def merge(path: str, wt: Path, base: bytes, ours: bytes, theirs: bytes) -> tuple[bytes, int]:
    """Three-way merge of LF texts with git merge-file; returns (result, number of conflicts)."""
    with tempfile.TemporaryDirectory() as tmp:
        files = []
        for label, data in (("ours", ours), ("base", base), ("theirs", theirs)):
            f = Path(tmp) / label
            f.write_bytes(data)
            files.append(str(f))
        r = git("merge-file", "-p", "-L", f"worktree:{path}", "-L", "base", "-L", f"main:{path}", *files,
                cwd=wt, check=False)
    if r.returncode < 0 or r.returncode > 127:
        raise RuntimeError(f"git merge-file failed on {path}: {r.stderr.decode()}")
    return r.stdout, r.returncode


def final_version(path: str, wt: Path, main: Path) -> tuple[str, bytes | None, bytes | None]:
    """(status, final, theirs) of one file. final None = delete the file; status CONFLICT = not resolved."""
    work = wt / WORK
    ours = read(wt / path)
    theirs = read(main / path)
    tracked = git("cat-file", "-e", f"HEAD:{path}", cwd=wt, check=False).returncode == 0
    base = git("show", f"HEAD:{path}", cwd=wt).stdout if tracked else read(work / "base" / path)
    b, o, t = lf(base), lf(ours), lf(theirs)

    resolved, sha_file = work / "resolved" / path, work / "resolved" / (path + ".theirs")
    if resolved.is_file() and sha_file.is_file():
        if sha_file.read_text().strip() == hashlib.sha256(t or b"").hexdigest():
            data = resolved.read_bytes()
            if b"<<<<<<<" in data or b">>>>>>>" in data:
                return "CONFLICT (resolved file still has markers)", None, theirs
            return "resolved by hand", data, theirs
        print(f"  note: main changed after {path} was resolved by hand, merging again")

    if o == t:
        return "same as main", theirs, theirs
    if t == b:  # main did not touch it: our version as it is
        return ("new file" if theirs is None else "clean (main unchanged)"), ours, theirs
    if o == b:  # we did not really change it (only line endings)
        return "same as main", theirs, theirs
    if b is None or o is None or t is None:
        what = ("both sides created it" if b is None else
                "deleted in the worktree, changed in main" if o is None else "deleted in main, changed in the worktree")
        status, data = f"CONFLICT ({what})", None
    else:
        data, n = merge(path, wt, b, o, t)
        if n == 0:
            return "merged with changes in main", data, theirs
        status = f"CONFLICT ({n} places)"
    out = work / "conflicts" / path
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data if data is not None else b"")
    sha_file.parent.mkdir(parents=True, exist_ok=True)
    sha_file.write_text(hashlib.sha256(t or b"").hexdigest())
    return status, None, theirs


def build_patch(finals: dict[str, tuple[bytes | None, bytes | None]], scratch: Path) -> bytes:
    """diff(theirs -> final) of all files, made in a scratch repo so new/deleted files get proper headers.
    Then check that it applies to a fresh copy of the theirs files and gives exactly the finals."""
    repo = scratch / "repo"
    repo.mkdir(parents=True)
    git("init", "-q", cwd=repo)
    for path, (theirs, _) in finals.items():
        if theirs is not None:
            (repo / path).parent.mkdir(parents=True, exist_ok=True)
            (repo / path).write_bytes(theirs)
    git("add", "-A", cwd=repo)
    git("-c", "user.name=patch", "-c", "user.email=patch@local", "commit", "-q", "--allow-empty", "-m", "main",
        cwd=repo)
    for path, (_, final) in finals.items():
        f = repo / path
        if final is None:
            f.unlink(missing_ok=True)
        else:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(final)
    git("add", "-N", "-A", cwd=repo)  # -N: new files show up in the diff
    patch = git("diff", "--binary", cwd=repo).stdout

    git("reset", "-q", "--hard", cwd=repo)
    git("clean", "-qfd", cwd=repo)
    (scratch / "p.patch").write_bytes(patch)
    if patch:
        git("apply", str(scratch / "p.patch"), cwd=repo)
    for path, (_, final) in finals.items():
        assert read(repo / path) == final, f"self-check: {path} after apply differs from the merged version"
    return patch


def run(name: str) -> int:
    """Make the patch; 0 = ready, 1 = conflicts left."""
    wt = Path(git("rev-parse", "--show-toplevel", cwd=Path.cwd()).stdout.decode().strip())
    main = main_root(wt)
    if main.resolve() == wt.resolve():
        raise SystemExit("Run this from a worktree, not from main")
    finals, conflicts = {}, []
    for path in changed_files(wt, name):
        status, final, theirs = final_version(path, wt, main)
        if final is not None and theirs is not None:  # keep main's line endings (no whole-file CRLF/LF diff)
            final = lf(final)
            if b"\r\n" in theirs:
                final = final.replace(b"\n", b"\r\n")
        print(f"{status:32s} {path}")
        if status.startswith("CONFLICT"):
            conflicts.append(path)
        elif final != theirs:
            finals[path] = (theirs, final)
    if conflicts:
        print(f"\n{len(conflicts)} conflict(s): see {WORK}/conflicts/, write the resolved files to {WORK}/resolved/"
              " (same path) and run again.")
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        patch = build_patch(finals, Path(tmp))
    out = wt / f"{name}.patch"
    out.write_bytes(patch)
    print(f"\nPatch: {out} ({len(finals)} files). It applies to main as it is now.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python make_patch.py <name>")
    sys.exit(run(sys.argv[1]))
