# ArcCharCalc

Python tool that extracts breakdown characteristics of MV insulators from
oscilloscope measurements (LeCroy CSV). It replaces the reference Excel workflow and
must reproduce its numbers. Thesis-wide rules: see `../CLAUDE.md`.

## At the start of every session (always, before any work)
1. Read `plan/PLAN.md` (current status, method in force, open decisions). When a step is
   done, update its "Τώρα" section and add the details (checks, numbers, scripts) to
   `plan/LOG.md`; new decisions go to `plan/DECISIONS.md`. Read LOG/DECISIONS only when needed.
2. Read the procedure note of the reference Excel workflow, the specification for this code
   (vault path in `../CLAUDE.md`, "Notes"; read-only, never edit the vault).
   If the code or plan disagrees with it, ask.
   Never write the supervisor's name in this repo (it is public on GitHub).

## How I want to work
- I'm learning Python, but I want to move faster: you may write the code.
- Work in small steps: one function or one change at a time.
  Before writing, show a short plan and wait for my OK.
- After writing, explain briefly what the code does. Explain line by line
  anything non-obvious (new syntax, numpy tricks, Python idioms).
- Prefer simple, readable code over clever code. Ask before adding a new dependency.
- Every function gets a docstring and type hints.
- Every numerical result must be checked against the reference Excel values
  (`../data/reference/`) before it counts as done. Propose how to check it.
- When there is an error, first show me how to read the traceback, then fix it.
- Answer in Greek. Code, names and comments in English.

## Project layout
- `src/arccharcalc/__init__.py`: `main()`, the entry point (`[project.scripts]`).
- Other modules in `src/arccharcalc/`: ONLY definitions (functions, classes,
  constants). No code at module top level.
- Data are OUTSIDE this repo, in `../data/raw/` (read-only). Never copy data into
  this repo, and never hard-code data paths in modules.
- Outputs go to `../results/`, never inside this repo.

## Environment (uv)
- Run: `uv run arccharcalc`
- Add a package: `uv add <name>`. Never use `pip install`.
- Recreate the environment: `uv sync`
- Never edit `uv.lock` by hand.

## Git
- Never run `git commit` or `git push`. I do that myself. You may suggest a
  commit message (English, imperative, e.g. "Add CSV reader").
- `git status`, `git diff` and `git log` are fine.
- Background sessions work in a worktree and never commit there either. They end with the
  `patch-for-main` skill: one patch, adapted to main as it is now, that I apply with `git apply`.

## Phase 2 conventions (agreed 2026-10-31, revised 2026-11-05, details in `plan/PLAN.md`)
- `generator.py`: only the per-unit double exponential `double_exp_pu` (unit peak) from the equivalent R, C
  of the generator (`MarxParams`). No U0, η or Up_ref.
- Phase A reference = `u_withstand.max() · double_exp_pu(t − τ)`: fixed shape AND fixed amplitude, the only free
  parameter is the shift τ. Never free T1, T2. `t_sync = t − τ`. Polarity is a separate quantity.
- Matching shifts the MEASURED time by τ onto a FIXED reference given as samples (`match` in `reference.py`,
  shared by Phase A and B). Window = measured front, 30% → 90% of the reference peak (or the measured max).
- The name `reference.py` is kept for the future time-fitting (matching) module.
- Charge and energy are integrated from t_sync = 0 (decision 2026-11-30): on the t_sync axis, in both
  withstand (C_g fit window too) and breakdown. Not from the onset, not from the oscilloscope's t = 0.
- Phase A done. Phase B (2026-11-10, in progress): reference = measured withstand on its t_sync axis (t_w − τ_A),
  scaled by `breakdown_amplitude` (measured peak, or Up_w·level/level_w if the shot is > 2 % below it).

## Verification
- Every number we compute must be checked against the reference Excel values
  (`../data/reference/`) before it counts as done.