"""Export shots to .xlsx, one file per shot, with the chosen waveforms against time (one sheet)."""

from pathlib import Path

import numpy as np
from openpyxl import Workbook

from arccharcalc.pipeline import Breakdown, Withstand
from arccharcalc.report import CSV_COLUMNS, file_stem, shot_columns


def export_xlsx(shots: list[Withstand | Breakdown], columns: list[str], out_dir: Path, campaign: str) -> list[Path]:
    """Write one `<file_stem>.xlsx` per shot in out_dir (created if missing, overwritten) and return the paths.

    One sheet "waveforms": a header row "name (unit)" and the chosen names of CSV_COLUMNS the shot has
    (t_sync always first), every sample as computed.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for shot in shots:
        wb = Workbook(write_only=True)  # rows are streamed to the file: faster and lighter than cell objects
        ws = wb.create_sheet("waveforms")
        wf = shot_columns(shot, ["t_sync", *columns])
        ws.append([f"{n} ({CSV_COLUMNS[n]})" for n in wf])
        for row in zip(*(np.asarray(x, dtype=float).tolist() for x in wf.values())):  # Python floats: exact, fast to write
            ws.append(list(row))
        path = out_dir / f"{file_stem(campaign, shot)}.xlsx"
        wb.save(path)
        paths.append(path)
    return paths
