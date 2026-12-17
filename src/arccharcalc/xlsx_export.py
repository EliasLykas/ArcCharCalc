"""Export shots to .xlsx, one file per shot: a summary sheet (Up, T1, tau, events) and a sheet with the chosen waveforms."""

from pathlib import Path

import numpy as np
from openpyxl import Workbook
from openpyxl.worksheet._write_only import WriteOnlyWorksheet  # the sheet type of Workbook(write_only=True)

from arccharcalc.pipeline import Breakdown, Withstand
from arccharcalc.report import CSV_COLUMNS, file_stem, shot_columns

EVENT_NAMES = ("fj", "Ip1", "Ip2")  # "li" deferred (draft 1), see pipeline.process_breakdown
EVENT_VALUES = {"t": "us", "u": "kV", "i_exc": "A", "q_exc": "uC", "e_exc": "mJ"}


def _write_columns(ws: WriteOnlyWorksheet, columns: dict[str, np.ndarray]) -> None:
    """Write a header row "name (unit)" and the columns (all of one shot, so of equal length)."""
    ws.append([f"{n} ({CSV_COLUMNS[n]})" for n in columns])
    arrays = [np.asarray(x, dtype=float).tolist() for x in columns.values()]  # Python floats: exact and fast to write
    for row in zip(*arrays):
        ws.append(list(row))


def _summary(wb: Workbook, shot: Withstand | Breakdown) -> None:
    """Sheet "summary": the header and one row with the values of this shot (events only for a breakdown)."""
    ws = wb.create_sheet("summary")
    head = ["shot", "level (kV)", "number", "Up (kV)", "T1 (us)", "tau (us)", "amplitude (kV)", "C_g (pF)"]
    head += [f"{ev} {v} ({unit})" for ev in EVENT_NAMES for v, unit in EVENT_VALUES.items()]
    ws.append(head)
    if isinstance(shot, Withstand):
        ws.append(["withstand", shot.level, shot.shot, shot.up, shot.t1, shot.tau, None, shot.c_g * 1000])
    else:
        row = ["breakdown", shot.level, shot.shot, shot.up, shot.t1, shot.tau, shot.amplitude, None]
        row += [shot.events[ev][v] if ev in shot.events else None for ev in EVENT_NAMES for v in EVENT_VALUES]
        ws.append(row)


def export_xlsx(shots: list[Withstand | Breakdown], columns: list[str], out_dir: Path, campaign: str) -> list[Path]:
    """Write one `<file_stem>.xlsx` per shot in out_dir (created if missing, overwritten) and return the paths.

    Sheets: "summary" and "waveforms" (the chosen names of CSV_COLUMNS the shot has, every sample as computed).
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for shot in shots:
        wb = Workbook(write_only=True)  # rows are streamed to the file: faster and lighter than cell objects
        _summary(wb, shot)
        _write_columns(wb.create_sheet("waveforms"), shot_columns(shot, columns))
        path = out_dir / f"{file_stem(campaign, shot)}.xlsx"
        wb.save(path)
        paths.append(path)
    return paths
