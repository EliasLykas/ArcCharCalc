"""Export a withstand shot and its breakdown shots to a single .xlsx file: a summary sheet and one sheet per shot with all its samples and Excel charts."""
# shortcut: temporary xlsx export for tests; delete this module, its CLI option and the dev dependency openpyxl when no longer needed.

from pathlib import Path

import numpy as np
from openpyxl import Workbook
from openpyxl.chart import Reference, ScatterChart, Series
from openpyxl.worksheet._write_only import WriteOnlyWorksheet  # the sheet type of Workbook(write_only=True)

from arccharcalc.generator import double_exp_pu
from arccharcalc.pipeline import Breakdown, Withstand
from arccharcalc.report import CSV_COLUMNS

EVENT_NAMES = ("fj", "Ip1", "Ip2")  # "li" deferred (draft 1), see pipeline.process_breakdown
EVENT_VALUES = {"t": "us", "u": "kV", "i_exc": "A", "q_exc": "uC", "e_exc": "mJ"}
CHART_ROWS = 22  # rows between the top-left corners of two charts on a sheet


def _write_columns(ws: WriteOnlyWorksheet, columns: dict[str, np.ndarray]) -> int:
    """Write a header row and the columns (may differ in length, short ones end in empty cells); return the row count."""
    ws.append(list(columns))
    arrays = [np.asarray(x, dtype=float).tolist() for x in columns.values()]  # Python floats: exact and fast to write
    n = max(len(a) for a in arrays)
    for k in range(n):
        ws.append([a[k] if k < len(a) else None for a in arrays])
    return n


def _series(ws: WriteOnlyWorksheet, x_col: int, y_col: int, first: int, last: int, title: str) -> Series:
    """A line (no markers) of column y_col against column x_col, rows first..last (1-based, header is row 1)."""
    s = Series(Reference(ws, min_col=y_col, min_row=first, max_row=last),
               Reference(ws, min_col=x_col, min_row=first, max_row=last), title=title)
    s.marker.symbol = "none"
    s.smooth = False
    return s


def _chart(title: str, x_title: str, y_title: str, series: list[Series]) -> ScatterChart:
    """A scatter chart with straight lines, as matplotlib's plot."""
    c = ScatterChart()
    c.title, c.style, c.width, c.height = title, 13, 26, 11
    c.x_axis.title, c.y_axis.title = x_title, y_title
    c.x_axis.delete = c.y_axis.delete = False  # without this, recent Excel versions hide the axes
    c.series.extend(series)
    return c


def _with_right_axis(left: ScatterChart, y_title: str, series: list[Series]) -> ScatterChart:
    """Add series on a second y axis on the right (same x axis), like matplotlib's twinx."""
    right = ScatterChart()
    right.series.extend(series)
    right.y_axis.axId = 200  # a new axis id = a second y axis
    right.y_axis.title = y_title
    right.y_axis.crosses = "max"  # drawn at the right end of the x axis
    right.y_axis.delete = False
    left += right
    return left


def _place(ws: WriteOnlyWorksheet, charts: list[ScatterChart], col: str) -> None:
    """Put the charts one under the other, starting at column col, right of the data."""
    for k, c in enumerate(charts):
        ws.add_chart(c, f"{col}{2 + CHART_ROWS * k}")


def _summary(wb: Workbook, w: Withstand, breakdowns: list[Breakdown]) -> None:
    """Sheet "summary": one row for the withstand and one per breakdown shot, with the event values."""
    ws = wb.create_sheet("summary")
    head = ["shot", "level (kV)", "number", "Up (kV)", "T1 (us)", "tau (us)", "amplitude (kV)", "C_g (pF)"]
    head += [f"{ev} {v} ({unit})" for ev in EVENT_NAMES for v, unit in EVENT_VALUES.items()]
    ws.append(head)
    ws.append(["withstand", w.level, w.shot, w.up, w.t1, w.tau, None, w.c_g * 1000])
    for b in breakdowns:
        row = ["breakdown", b.level, b.shot, b.up, b.t1, b.tau, b.amplitude, None]
        row += [b.events[ev][v] if ev in b.events else None for ev in EVENT_NAMES for v in EVENT_VALUES]
        ws.append(row)


def _withstand_sheet(wb: Workbook, w: Withstand) -> None:
    """Sheet of the withstand: its waveforms, the double exponential and the Q-V line, with the two plots of plot_run."""
    ws = wb.create_sheet(f"{w.level}_{w.shot:05d}_withstand")
    t_w = w.t_sync + w.tau
    u_fit = np.array([0.0, w.up])
    q = w.q if w.q is not None else np.array([])  # runs stored before 2026-11-27 have no withstand charge
    columns = {"t_sync (us)": w.t_sync, "u (kV)": w.u, "q_coarse (uC)": q,
               "t_w (us)": t_w, "u_double_exp (kV)": w.up * double_exp_pu(t_w),
               "fit u (kV)": u_fit, "fit q = C_g u (uC)": w.c_g * u_fit}
    n = _write_columns(ws, columns)
    last = n + 1
    _place(ws, [
        _chart(f"Withstand {w.level}kV/{w.shot}, Up {w.up:.3f} kV, tau_A {w.tau:+.4f} us", "Time (us)", "Amplitude (kV)",
               [_series(ws, 1, 2, 2, last, "Withstand"), _series(ws, 4, 5, 2, last, "Double exponential")]),
        _chart(f"Q-V of withstand {w.level}kV/{w.shot} (coarse current), C_g {w.c_g * 1000:.2f} pF", "Voltage (kV)", "Charge (uC)",
               [_series(ws, 2, 3, 2, last, "Q-V"), _series(ws, 6, 7, 2, 3, "Q = C_g U")]),
    ], "J")


def _breakdown_sheet(wb: Workbook, w: Withstand, b: Breakdown) -> None:
    """Sheet of one breakdown shot: all its waveforms, the reference on its own axis and the plots of plot_run."""
    ws = wb.create_sheet(f"{b.level}_{b.shot:05d}")
    wf = b.waveforms
    times = {name: ev["t"] for name, ev in b.events.items()}
    lo, hi = min(times.values()) - 0.5, max(times.values()) + 1.0  # the window of plot_events
    inside = (wf["t_sync"] >= lo) & (wf["t_sync"] <= hi)
    u_lo, u_hi = wf["u"][inside].min(), wf["u"][inside].max()
    columns = {f"{name} ({unit})": wf[name] for name, unit in CSV_COLUMNS.items() if name in wf}  # i_fine optional
    columns["t_ref (us)"] = w.t_sync  # the scaled withstand reference, on its own axis as plot_run draws it
    columns["u_ref (kV)"] = b.amplitude * w.u / w.up
    # Vertical event lines: two points (t, lowest U) and (t, highest U) inside the window per event.
    columns["event t (us)"] = np.repeat(list(times.values()), 2)
    columns["event u (kV)"] = np.tile([u_lo, u_hi], len(times))
    n = _write_columns(ws, columns)
    last = n + 1
    col = {name.split(" (")[0]: k + 1 for k, name in enumerate(columns)}  # column number of each waveform, 1-based

    def line(y: str, title: str, x: str = "t_sync") -> Series:
        """Waveform column y against column x (default t_sync), over all sample rows of this sheet."""
        return _series(ws, col[x], col[y], 2, last, title)

    name = f"breakdown shot {b.level}kV/{b.shot}"
    event_lines = [_series(ws, col["event t"], col["event u"], 2 + 2 * k, 3 + 2 * k, ev) for k, ev in enumerate(times)]
    events_u = _with_right_axis(_chart(f"Events, {name}: U and I_exc", "Time (us)", "U (kV)", [line("u", "U")] + event_lines),
                                "I_exc (A)", [line("i_exc", "I_exc")])
    events_q = _with_right_axis(_chart(f"Events, {name}: Q_exc and E_exc", "Time (us)", "Q_exc (uC)", [line("q_exc", "Q_exc")]),
                                "E_exc (mJ)", [line("e_exc", "E_exc")])
    for c in (events_u, events_q):
        c.x_axis.scaling.min, c.x_axis.scaling.max = lo, hi
    _place(ws, [
        _chart(f"Breakdown {b.level}kV/{b.shot}, Up {b.up:.3f} kV, tau_B {b.tau:+.4f} us, vs withstand {w.level}kV/{w.shot}",
               "Time (us)", "Amplitude (kV)", [line("u", "Breakdown"), line("u_ref", "Withstand (scaled)", x="t_ref")]),
        events_u,
        events_q,
        _chart(f"Discharge current, {name}", "Time (us)", "Current (A)",
               [line("i_exc", "I_exc = I - I_c"), line("i_c", "I_c = C_g * dU_ref/dt")]),
        _chart(f"Charge, {name}", "Time (us)", "Charge (uC)", [line("q_coarse", "Q (coarse)"), line("q_g", "Q_g = C_g * U_ref")]),
        _chart(f"Currents, {name}", "Time (us)", "Current (A)", [line("i_coarse", "Coarse")] + ([line("i_fine", "Fine")] if "i_fine" in wf else [])),
        _with_right_axis(_chart(f"Breakdown shot {b.level}kV/{b.shot}", "Time (us)", "Current, coarse (A)", [line("i_coarse", "Current, coarse")]),
                         "Voltage (kV)", [line("u", "Voltage")]),
    ], "R")


def export_xlsx(w: Withstand, breakdowns: list[Breakdown], out_dir: Path, name: str) -> Path:
    """Write a withstand and its breakdowns to `<name>.xlsx` in out_dir (created if missing, overwritten) and return its path.

    Sheets: "summary", the withstand and one per breakdown shot. Every sample is written as stored (no thinning),
    with the Excel charts of `report.plot_run` next to the data.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    wb = Workbook(write_only=True)  # rows are streamed to the file: ~7 million cells would not fit in memory as cell objects
    _summary(wb, w, breakdowns)
    _withstand_sheet(wb, w)
    for b in breakdowns:
        _breakdown_sheet(wb, w, b)
    path = out_dir / f"{name}.xlsx"
    wb.save(path)
    return path
