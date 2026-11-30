---
name: patch-for-main
description: Turn the work of a background session (in its worktree) into ONE patch that applies to the current working copy of main, adapted to what other agents or the user changed meanwhile, and checked. Use at the end of every background session that changed files, or when the user asks for "the patch" / "patch-for-main".
---

# patch-for-main

Background sessions work in a worktree (`.claude/worktrees/<name>`) and may not write to main. The user applies
the work by hand with `git apply`. Other agents do the same, so main's working copy may have changed since the
worktree started. This skill makes a patch that fits main **as it is now** and says what was adapted.

Never write to main, never commit, never push. Main is only read.

## While working (before the end)
- A file that exists only in main's working copy (not in git there, e.g. an ignored file): when you copy it into
  the worktree to edit it, first save the copy unchanged at `.patch-work/base/<same path>`. That is its base.
- `plan/PLAN.md`: edit it in the worktree like any file (log every change, as CLAUDE.md says).
  If it is not in the worktree's git HEAD, copy it from main and save its base as above.

## At the end
1. Run from the worktree root (`<name>` = the worktree folder name):
   `python .claude/skills/patch-for-main/make_patch.py <name>`
   (the script is in the worktree; if this worktree has none, use main's copy:
   `python <main>/.claude/skills/patch-for-main/make_patch.py <name>`).
   It prints one line per file: `clean (main unchanged)`, `merged with changes in main`, `new file`,
   `same as main`, `resolved by hand` or `CONFLICT`.
2. **Conflicts** (exit code 1): for each file in `.patch-work/conflicts/`, read both sides between the markers.
   - Mechanical (both added lines at the same place, e.g. two PLAN entries; imports): keep both, in a sensible order.
   - Real (same function or value changed in two different ways): STOP and ask the user, showing both sides.
   Write the resolved file to `.patch-work/resolved/<same path>` (no markers) and run step 1 again.
3. **Merged files** (`merged with changes in main`, `resolved by hand`): git saw no text conflict, but the code
   may still not fit. Read what main changed in those files and in the modules they import (compare main's file
   with the worktree's HEAD version, e.g. `diff <(git show HEAD:<path>) <main>/<path>`). Check that names,
   signatures and return values the new code uses still exist and mean the same.
4. **Test against main as it is now**: copy main's `src/` (and any other file the patch touches, same paths) to a
   scratch folder in `$CLAUDE_JOB_DIR/tmp`, run `git apply <patch>` inside that folder (git apply also works
   outside a repo), and run the checks of this change with `PYTHONPATH=<scratch>/src`. Never test only in the worktree.
5. **Report to the user**, in Greek:
   - the patch path: `.claude/worktrees/<name>/<name>.patch`
   - one line per file: what changed and whether it was adapted to other work (and how)
   - what the test checked, and what was not checked
   - the commands, run from the `ArcCharCalc` folder, one per line:
     `git apply --check .claude\worktrees\<name>\<name>.patch` (only checks; run it right before applying)
     `git apply .claude\worktrees\<name>\<name>.patch`
   - a suggested commit message.
   If `--check` fails later, main changed again after the patch was made: run this skill again.

## Notes
- `git apply` in main may turn LF into CRLF (core.autocrlf=true). Git does not count that as a change.
- The patch includes new files and deletions. Files under `.patch-work/` and `<name>.patch` are never in it.
- After the user applied the patch, the worktree can go: `git worktree remove .claude/worktrees/<name>`
  (the user runs it, or asks for it).
