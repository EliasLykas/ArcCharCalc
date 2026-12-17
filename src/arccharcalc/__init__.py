import sqlite3
import sys
from pathlib import Path

from arccharcalc.db import (
    campaign_polarity,
    connect,
    import_campaign,
    list_shots,
    load_breakdown_choice,
    load_withstand_choice,
    resume_breakdown,
    resume_withstand,
    save_breakdown,
    save_withstand,
)
from arccharcalc.gui import run as run_gui
from arccharcalc.io_lecroy import DEFAULT_CHANNELS
from arccharcalc.pipeline import Breakdown, Withstand
from arccharcalc.report import CSV_COLUMNS, export_csv, export_txt, plot_run, print_run
from arccharcalc.xlsx_export import export_xlsx

USAGE = ("usage: arccharcalc <database file> <campaign> <level> <shot> <withstand level> <withstand shot>\n"
         "   or: arccharcalc gui [database file]\n"
         "   or: arccharcalc import <database file> <campaign folder> <polarity> [<voltage>,<coarse current>[,<fine current>]]\n"
         "   or: arccharcalc show <database file> <campaign>\n"
         "   or: arccharcalc export <database file> <campaign> <output folder> [csv|xlsx|txt]")


def _open_existing(db_file: str) -> sqlite3.Connection:
    """Connect to a database file that must already exist (connect() would silently create an empty one)."""
    if not Path(db_file).is_file():
        raise ValueError(f"Database file {db_file} not found (run `arccharcalc import` first)")
    return connect(Path(db_file))


def _saved(con: sqlite3.Connection, campaign: str) -> list[tuple[Withstand, list[Breakdown]]]:
    """All saved analyses of a campaign, computed again from the stored choices: one (withstand, breakdowns) per
    saved withstand shot. Prints a warning for a breakdown saved before its withstand changed (save it again)."""
    polarity = campaign_polarity(con, campaign)
    shots = list_shots(con, campaign)
    groups = []
    for w_level, w_number, is_w in shots:
        if not is_w or load_withstand_choice(con, campaign, w_level, w_number) is None:
            continue
        w = resume_withstand(con, campaign, w_level, w_number, polarity)[0]
        breakdowns = []
        for level, number, is_w in shots:
            choice = None if is_w else load_breakdown_choice(con, campaign, level, number)
            if choice is None or (choice.w_level, choice.w_shot) != (w_level, w_number):
                continue
            b, _, _, stale = resume_breakdown(con, campaign, level, number, polarity, w)
            if stale:
                print(f"Warning: {level}/{number:05d} was saved before tau_A or C_g of its withstand changed; save it again")
            breakdowns.append(b)
        groups.append((w, breakdowns))
    if not groups:
        raise ValueError(f"Nothing saved for campaign {campaign}")
    return groups


def _name(campaign: str, w: Withstand) -> str:
    """Prefix of exported files: campaign and withstand shot, e.g. 56-1-2sheds_LI-1.2-50_pos_w11kV-00000."""
    return f"{campaign}_w{w.level}kV-{w.shot:05d}"


def main() -> None:
    """Command line entry point (`uv run arccharcalc ...`): import, process, gui, show or export, from sys.argv."""
    # Copy a campaign into the database (the raw CSVs are only read here). Channels: voltage, coarse current and
    # optionally fine current, e.g. C3,C4 (two channels); without them C3,C4,C2 (io_lecroy.DEFAULT_CHANNELS):
    #   arccharcalc import ../results/arccharcalc.sqlite ../data/raw/56-1-2sheds_LI-1.2-50_pos +1
    #   arccharcalc import ../results/arccharcalc.sqlite ../data/raw/56-1-2sheds_LI-1.2-50_pos +1 C3,C4
    # Process one breakdown shot against a withstand shot of the same campaign and save it (all 6 arguments required).
    # Stored choices (e.g. corrected in the GUI) are kept; shots never saved get the automatic values:
    #   arccharcalc ../results/arccharcalc.sqlite 56-1-2sheds_LI-1.2-50_pos 15.5 3 11 0
    # Open the GUI (correct tau_A, C_g, tau_B, amplitude by hand; the database can also be chosen in the window):
    #   arccharcalc gui ../results/arccharcalc.sqlite
    # Print and plot everything saved for a campaign (computed again from the stored choices):
    #   arccharcalc show ../results/arccharcalc.sqlite 56-1-2sheds_LI-1.2-50_pos
    # Write the computed waveforms of everything saved for a campaign to CSV, one file per shot (for checks in Excel):
    #   arccharcalc export ../results/arccharcalc.sqlite 56-1-2sheds_LI-1.2-50_pos ../results/csv
    # or one .xlsx per shot (summary + all waveforms), or one ATP point-source .txt per shot and waveform (t_sync >= 0):
    #   arccharcalc export ../results/arccharcalc.sqlite 56-1-2sheds_LI-1.2-50_pos ../results/xlsx xlsx

    if len(sys.argv) > 1 and sys.argv[1] == "import":
        if len(sys.argv) < 5:
            raise ValueError(USAGE)
        channels = DEFAULT_CHANNELS
        if len(sys.argv) > 5:
            names = sys.argv[5].split(",")
            if len(names) not in (2, 3):
                raise ValueError(USAGE)
            channels = dict(zip(("u", "i_coarse", "i_fine"), names + [None]))  # [None]: no fine current if 2 names
        con = connect(Path(sys.argv[2]))
        new, skipped, bad = import_campaign(con, Path(sys.argv[3]), int(sys.argv[4]), channels)
        con.close()
        print(f"Imported {new} new shots, skipped {skipped} already in the database, left out {len(bad)}")
        for line in bad:
            print("  " + line)
        return

    if len(sys.argv) > 1 and sys.argv[1] == "gui":
        run_gui(Path(sys.argv[2]) if len(sys.argv) > 2 else None)
        return

    if len(sys.argv) > 1 and sys.argv[1] == "show":
        if len(sys.argv) < 4:
            raise ValueError(USAGE)
        con = _open_existing(sys.argv[2])
        groups = _saved(con, sys.argv[3])
        con.close()
        for w, breakdowns in groups:
            print_run(w, breakdowns)
            plot_run(w, breakdowns)
        return

    if len(sys.argv) > 1 and sys.argv[1] == "export":
        if len(sys.argv) < 5:
            raise ValueError(USAGE)
        fmt = sys.argv[5] if len(sys.argv) > 5 else "csv"
        if fmt not in ("csv", "xlsx", "txt"):
            raise ValueError(USAGE)
        con = _open_existing(sys.argv[2])
        campaign = sys.argv[3]
        groups = _saved(con, campaign)
        con.close()
        paths = []
        for w, breakdowns in groups:
            if fmt in ("xlsx", "txt"):
                export = export_xlsx if fmt == "xlsx" else export_txt
                paths += export([w, *breakdowns], list(CSV_COLUMNS), Path(sys.argv[4]), campaign)
            else:
                paths += export_csv(w, breakdowns, Path(sys.argv[4]), _name(campaign, w))
        for p in paths:
            print(f"Wrote {p}")
        return

    if len(sys.argv) < 7:
        raise ValueError(USAGE)
    db_file, campaign, level, shot, w_level, w_shot = sys.argv[1:7]
    con = _open_existing(db_file)
    polarity = campaign_polarity(con, campaign)
    w, tau_a_auto, c_g_auto = resume_withstand(con, campaign, w_level, int(w_shot), polarity)
    b, amplitude_auto, tau_b_auto, _ = resume_breakdown(con, campaign, level, int(shot), polarity, w)
    with con:  # one transaction: both rows are stored, or nothing if anything fails
        save_withstand(con, campaign, w, tau_a_auto, c_g_auto)
        save_breakdown(con, campaign, w, b, amplitude_auto, tau_b_auto)
    con.close()
    print(f"\nSaved {level}/{int(shot):05d} (withstand {w_level}/{int(w_shot):05d}) in {db_file}")
    print_run(w, [b])
    plot_run(w, [b])
