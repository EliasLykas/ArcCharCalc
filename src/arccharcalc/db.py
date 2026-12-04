"""SQLite database: a copy of the oscilloscope shots and the current analysis of each shot, see plan/ADR-002_database.md.

Computed waveforms are not stored: they are computed again from the raw shot and the stored choices
(tau_A, C_g, amplitude, tau_B) with `process_withstand` / `process_breakdown`.
"""

import hashlib
import re
import sqlite3
import dataclasses
import subprocess
import sys
from datetime import datetime
from importlib.metadata import version
from pathlib import Path

import numpy as np

from arccharcalc.io_lecroy import read_lecroy_header, read_shot
from arccharcalc.pipeline import (
    Breakdown,
    Withstand,
    align_breakdown,
    align_withstand,
    process_breakdown,
    process_withstand,
)

# Waveforms are stored as raw bytes of little-endian float64, exactly the numbers read_shot gives.
# shortcut: float64 ~0.4 MB per channel and shot; if the file grows past ~10 GB, use float32/zlib or HDF5.
BLOB_DTYPE = "<f8"

SCHEMA = """
CREATE TABLE IF NOT EXISTS campaign (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL UNIQUE,      -- campaign folder name, e.g. 2024-04-15_56-1-2sheds_LI-1.2-50_pos
    polarity   INTEGER NOT NULL CHECK (polarity IN (-1, 1)),
    source_dir TEXT NOT NULL              -- where the raw CSVs were read from
);
CREATE TABLE IF NOT EXISTS shot (
    id           INTEGER PRIMARY KEY,
    campaign_id  INTEGER NOT NULL REFERENCES campaign(id),
    level        TEXT NOT NULL,           -- as in the file name, e.g. "15.5"
    number       INTEGER NOT NULL,        -- oscilloscope number, counted from 0
    is_withstand INTEGER NOT NULL CHECK (is_withstand IN (0, 1)),
    trig_time    TEXT NOT NULL,           -- "YYYY-MM-DD HH:MM:SS", from the C3 header
    n_c2 INTEGER NOT NULL, n_c3 INTEGER NOT NULL, n_c4 INTEGER NOT NULL,  -- samples per file, before the cut
    sha256       TEXT NOT NULL,           -- of the C2, C3, C4 files together
    t  BLOB NOT NULL,                     -- us, common time axis (read_shot)
    c2 BLOB NOT NULL, c3 BLOB NOT NULL, c4 BLOB NOT NULL,  -- V, as recorded (no offset, no scaling)
    UNIQUE (campaign_id, level, number)
);
CREATE TABLE IF NOT EXISTS withstand_analysis (  -- one row per withstand shot: Phase A choices and values
    shot_id       INTEGER PRIMARY KEY REFERENCES shot(id),
    tau_a_us      REAL NOT NULL,          -- tau_A used (automatic or set by hand)
    tau_a_auto_us REAL NOT NULL,          -- from align_withstand
    cg_nf         REAL NOT NULL,          -- C_g used (C4)
    cg_auto_nf    REAL NOT NULL,          -- from the Q-V fit at tau_a_us
    up_kv         REAL NOT NULL,
    t1_us         REAL NOT NULL,
    saved         TEXT NOT NULL,          -- local time "YYYY-MM-DD HH:MM:SS"
    git_commit    TEXT NOT NULL           -- code version; "-dirty" = uncommitted changes, "v0.1.0" = installed app, "unknown" = no git
);
CREATE TABLE IF NOT EXISTS breakdown_analysis (  -- one row per breakdown shot: Phase B choices and values
    shot_id           INTEGER PRIMARY KEY REFERENCES shot(id),
    withstand_shot_id INTEGER NOT NULL REFERENCES withstand_analysis(shot_id),
    tau_a_used_us     REAL NOT NULL,      -- tau_A of the withstand when saved; if it differs now, tau_B is stale
    cg_used_nf        REAL NOT NULL,      -- C_g of the withstand when saved; the same check
    amplitude_kv      REAL NOT NULL,      -- amplitude used (automatic or set by hand)
    amplitude_auto_kv REAL NOT NULL,      -- from align_breakdown
    tau_b_us          REAL NOT NULL,      -- tau_B used
    tau_b_auto_us     REAL NOT NULL,      -- from align_breakdown, moved with tau_A as in the GUI
    up_kv             REAL NOT NULL,
    t1_us             REAL,               -- NULL if the front does not reach 90 %
    saved             TEXT NOT NULL,
    git_commit        TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS event (        -- fj, Ip1, ... of a breakdown shot, as last saved
    shot_id  INTEGER NOT NULL REFERENCES breakdown_analysis(shot_id),
    name     TEXT NOT NULL,
    t_us     REAL NOT NULL,               -- on t_sync
    u_kv     REAL NOT NULL,
    i_exc_a  REAL NOT NULL,
    q_exc_uc REAL NOT NULL,
    e_exc_mj REAL NOT NULL,
    PRIMARY KEY (shot_id, name)
);
"""

CHANNELS = ("C2", "C3", "C4")


def connect(path: Path) -> sqlite3.Connection:
    """Open (or create) the database file and make sure the tables exist."""
    con = sqlite3.connect(path)
    if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'run'").fetchone():  # ADR-001 file: other event table
        con.close()
        raise ValueError(f"{path} has the old format (runs, ADR-001): migrate it to a new file first")
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA)
    return con


def _blob(x: np.ndarray) -> bytes:
    """Bytes of a waveform, in the one dtype the database uses."""
    return np.asarray(x, dtype=BLOB_DTYPE).tobytes()


def _sha256(paths: list[Path]) -> str:
    """One SHA-256 over the contents of several files, in the given order."""
    h = hashlib.sha256()
    for p in paths:
        h.update(p.read_bytes())
    return h.hexdigest()


def _shot_id(con: sqlite3.Connection, campaign: str, level: str, number: int) -> int:
    """Database id of one shot. ValueError if it is not in the database."""
    row = con.execute(
        "SELECT s.id FROM shot s JOIN campaign c ON c.id = s.campaign_id WHERE c.name = ? AND s.level = ? AND s.number = ?",
        (campaign, level, number),
    ).fetchone()
    if row is None:
        raise ValueError(f"Shot {level}/{number:05d} of campaign {campaign} is not in the database")
    return row[0]


def _git_commit() -> str:
    """Commit of the code that runs now, with "-dirty" if there are uncommitted changes ("unknown" without git).

    In the installed app (PyInstaller) there is no git repository: the version from pyproject.toml, e.g. "v0.1.0".
    """
    if getattr(sys, "frozen", False):  # set only by PyInstaller
        return "v" + version("arccharcalc")
    code_dir = Path(__file__).parent
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=code_dir,
                                capture_output=True, text=True, check=True).stdout.strip()
        status = subprocess.run(["git", "status", "--porcelain"], cwd=code_dir,
                                capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):  # git not installed, or not a git repository
        return "unknown"
    return commit + ("-dirty" if status else "")


def _now() -> str:
    """Local time as "YYYY-MM-DD HH:MM:SS"."""
    return datetime.now().isoformat(sep=" ", timespec="seconds")


@dataclasses.dataclass
class WithstandChoice:
    """The stored Phase A choices of a withstand shot (the values are computed again from them)."""

    tau_a: float  # μs, used
    tau_a_auto: float  # μs, from align_withstand
    c_g: float  # nF, used
    c_g_auto: float  # nF, from the Q-V fit at tau_a


@dataclasses.dataclass
class BreakdownChoice:
    """The stored Phase B choices of a breakdown shot, and the withstand they were made against."""

    w_level: str
    w_shot: int
    tau_a_used: float  # μs, tau_A of the withstand when saved
    c_g_used: float  # nF, C_g of the withstand when saved
    amplitude: float  # kV, used
    amplitude_auto: float  # kV, from align_breakdown
    tau_b: float  # μs, used
    tau_b_auto: float  # μs, from align_breakdown (moved with tau_A)


def save_withstand(con: sqlite3.Connection, campaign: str, w: Withstand, tau_a_auto: float, c_g_auto: float) -> None:
    """Store (or replace) the Phase A analysis of the withstand shot: its choices, Up, T1, time and code version.

    w is the result in use (w.tau, w.c_g may be set by hand). Call it inside `with con:`, together with the
    breakdowns made against this withstand, so they never disagree.
    """
    shot_id = _shot_id(con, campaign, w.level, w.shot)
    con.execute(
        "INSERT OR REPLACE INTO withstand_analysis (shot_id, tau_a_us, tau_a_auto_us, cg_nf, cg_auto_nf, up_kv, t1_us,"
        " saved, git_commit) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (shot_id, w.tau, tau_a_auto, w.c_g, c_g_auto, w.up, w.t1, _now(), _git_commit()),
    )


def save_breakdown(
    con: sqlite3.Connection, campaign: str, w: Withstand, b: Breakdown, amplitude_auto: float, tau_b_auto: float
) -> None:
    """Store (or replace) the analysis of one breakdown shot: its choices against withstand w, Up, T1 and the events.

    The old events of the shot are deleted first, so an event that is gone now (e.g. no Ip2) does not stay.
    """
    shot_id = _shot_id(con, campaign, b.level, b.shot)
    w_id = _shot_id(con, campaign, w.level, w.shot)
    con.execute("DELETE FROM event WHERE shot_id = ?", (shot_id,))
    con.execute(
        "INSERT OR REPLACE INTO breakdown_analysis (shot_id, withstand_shot_id, tau_a_used_us, cg_used_nf, amplitude_kv,"
        " amplitude_auto_kv, tau_b_us, tau_b_auto_us, up_kv, t1_us, saved, git_commit)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (shot_id, w_id, w.tau, w.c_g, b.amplitude, amplitude_auto, b.tau, tau_b_auto, b.up, b.t1, _now(), _git_commit()),
    )
    con.executemany(
        "INSERT INTO event (shot_id, name, t_us, u_kv, i_exc_a, q_exc_uc, e_exc_mj) VALUES (?, ?, ?, ?, ?, ?, ?)",
        [(shot_id, name, ev["t"], ev["u"], ev["i_exc"], ev["q_exc"], ev["e_exc"]) for name, ev in b.events.items()],
    )


def load_withstand_choice(con: sqlite3.Connection, campaign: str, level: str, number: int) -> WithstandChoice | None:
    """The stored Phase A choices of a withstand shot, or None if it was never saved."""
    row = con.execute(
        "SELECT tau_a_us, tau_a_auto_us, cg_nf, cg_auto_nf FROM withstand_analysis WHERE shot_id = ?",
        (_shot_id(con, campaign, level, number),),
    ).fetchone()
    return None if row is None else WithstandChoice(*row)


def load_breakdown_choice(con: sqlite3.Connection, campaign: str, level: str, number: int) -> BreakdownChoice | None:
    """The stored Phase B choices of a breakdown shot, or None if it was never saved."""
    row = con.execute(
        "SELECT s.level, s.number, a.tau_a_used_us, a.cg_used_nf, a.amplitude_kv, a.amplitude_auto_kv, a.tau_b_us,"
        " a.tau_b_auto_us FROM breakdown_analysis a JOIN shot s ON s.id = a.withstand_shot_id WHERE a.shot_id = ?",
        (_shot_id(con, campaign, level, number),),
    ).fetchone()
    return None if row is None else BreakdownChoice(*row)


def resume_withstand(
    con: sqlite3.Connection, campaign: str, level: str, number: int, polarity: int
) -> tuple[Withstand, float, float]:
    """Phase A of a withstand shot with its stored choices (tau_A, C_g), or the automatic ones if never saved.

    Returns (w, tau_a_auto, c_g_auto): the result in use and the automatic values, as `save_withstand` takes them.
    """
    t_w, ch_w = load_shot(con, campaign, level, number)
    choice = load_withstand_choice(con, campaign, level, number)
    if choice is None:
        tau_a = align_withstand(t_w, ch_w, polarity)
        w = process_withstand(t_w, ch_w, level, number, polarity, tau_a)
        return w, tau_a, w.c_g
    w = process_withstand(t_w, ch_w, level, number, polarity, choice.tau_a)
    c_g_auto = w.c_g  # the Q-V fit at the stored tau_A
    return dataclasses.replace(w, c_g=choice.c_g), choice.tau_a_auto, c_g_auto


def resume_breakdown(
    con: sqlite3.Connection, campaign: str, level: str, number: int, polarity: int, w: Withstand
) -> tuple[Breakdown, float, float, bool]:
    """Phase B of a breakdown shot against withstand w, with its stored choices (amplitude, tau_B) or the automatic ones.

    Stored choices are used only if they were made against the same withstand shot. If its tau_A changed since,
    tau_B (and its automatic value) move by the same amount, as in the GUI, so the shot stays where it was on the
    reference. Returns (b, amplitude_auto, tau_b_auto, stale): stale is True if tau_A or C_g of the withstand
    changed since the save (the stored values in the database are then out of date: save again).
    """
    t, channels = load_shot(con, campaign, level, number)
    choice = load_breakdown_choice(con, campaign, level, number)
    if choice is None or (choice.w_level, choice.w_shot) != (w.level, w.shot):
        amplitude, tau_b = align_breakdown(t, channels, level, polarity, w)
        return process_breakdown(t, channels, level, number, polarity, w, amplitude, tau_b), amplitude, tau_b, False
    shift = w.tau - choice.tau_a_used
    stale = abs(shift) > 1e-9 or abs(w.c_g - choice.c_g_used) > 1e-9  # tolerance as GUI _manual
    b = process_breakdown(t, channels, level, number, polarity, w, choice.amplitude, choice.tau_b + shift)
    return b, choice.amplitude_auto, choice.tau_b_auto + shift, stale


def campaign_polarity(con: sqlite3.Connection, campaign: str) -> int:
    """Polarity (+1/-1) stored for a campaign at import. ValueError if the campaign is not in the database."""
    row = con.execute("SELECT polarity FROM campaign WHERE name = ?", (campaign,)).fetchone()
    if row is None:
        raise ValueError(f"Campaign {campaign} is not in the database (run `arccharcalc import` first)")
    return row[0]


def list_campaigns(con: sqlite3.Connection) -> list[str]:
    """Names of all campaigns in the database, sorted."""
    return [name for (name,) in con.execute("SELECT name FROM campaign ORDER BY name")]


def list_shots(con: sqlite3.Connection, campaign: str) -> list[tuple[str, int, bool]]:
    """All shots of one campaign as (level, number, is_withstand), sorted by level (as a number) and number."""
    rows = con.execute(
        "SELECT s.level, s.number, s.is_withstand FROM shot s JOIN campaign c ON c.id = s.campaign_id"
        " WHERE c.name = ? ORDER BY CAST(s.level AS REAL), s.number",
        (campaign,),
    )
    return [(level, number, bool(w)) for level, number, w in rows]


def load_shot(con: sqlite3.Connection, campaign: str, level: str, number: int) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Read one shot from the database, in the same form as `read_shot`.

    Returns (t, channels): the common time axis in microseconds and a dict
    {"C2": ..., "C3": ..., "C4": ...} of amplitudes in volts. The arrays are
    read-only views of the stored bytes (numpy raises an error if code writes into them).
    """
    row = con.execute(
        "SELECT s.t, s.c2, s.c3, s.c4 FROM shot s JOIN campaign c ON c.id = s.campaign_id"
        " WHERE c.name = ? AND s.level = ? AND s.number = ?",
        (campaign, level, number),
    ).fetchone()
    if row is None:
        raise ValueError(f"Shot {level}/{number:05d} of campaign {campaign} is not in the database")
    t, *channels = (np.frombuffer(blob, dtype=BLOB_DTYPE) for blob in row)
    return t, dict(zip(CHANNELS, channels))


def import_campaign(con: sqlite3.Connection, campaign_dir: Path, polarity: int) -> tuple[int, int]:
    """Copy all shots of one campaign folder into the database. The raw files are only read.

    Every subfolder (one per charging level) is searched for `C3_<level>_<no>.csv`;
    C2 and C4 of the same shot are read with `read_shot`. A subfolder whose name
    contains "Withstand" holds withstand shots.

    A shot already in the database with the same SHA-256 is skipped. If its files
    changed, a ValueError is raised: raw data should never change.

    Returns (new, skipped): the number of shots added and skipped.
    """
    with con:  # one transaction: all shots or none
        row = con.execute("SELECT id, polarity FROM campaign WHERE name = ?", (campaign_dir.name,)).fetchone()
        if row is None:
            campaign_id = con.execute(
                "INSERT INTO campaign (name, polarity, source_dir) VALUES (?, ?, ?)",
                (campaign_dir.name, polarity, str(campaign_dir.resolve())),
            ).lastrowid
        elif row[1] != polarity:
            raise ValueError(f"Campaign {campaign_dir.name} is already stored with polarity {row[1]:+d}")
        else:
            campaign_id = row[0]

        new = skipped = 0
        for level_dir in sorted(p for p in campaign_dir.iterdir() if p.is_dir()):
            for c3_file in sorted(level_dir.glob("C3_*.csv")):
                m = re.fullmatch(r"C3_(.+)_(\d{5})\.csv", c3_file.name)
                if m is None:
                    raise ValueError(f"Unexpected file name: {c3_file}")
                level, number = m.group(1), int(m.group(2))
                files = [level_dir / f"{name}_{level}_{number:05d}.csv" for name in CHANNELS]
                sha = _sha256(files)

                old = con.execute(
                    "SELECT sha256 FROM shot WHERE campaign_id = ? AND level = ? AND number = ?",
                    (campaign_id, level, number),
                ).fetchone()
                if old is not None:
                    if old[0] != sha:
                        raise ValueError(f"Raw files of {level}/{number:05d} changed since the import")
                    skipped += 1
                    continue

                t, channels = read_shot(level_dir, level, number)
                n = [read_lecroy_header(f)[0] for f in files]
                trig_time = read_lecroy_header(files[1])[1]  # C3
                con.execute(
                    "INSERT INTO shot (campaign_id, level, number, is_withstand, trig_time, n_c2, n_c3, n_c4,"
                    " sha256, t, c2, c3, c4) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (campaign_id, level, number, int("Withstand" in level_dir.name), trig_time, *n,
                     sha, _blob(t), *(_blob(channels[name]) for name in CHANNELS)),
                )
                new += 1
    return new, skipped
