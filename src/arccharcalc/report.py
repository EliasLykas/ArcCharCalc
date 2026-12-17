"""Print, plot and export the results of one withstand shot and its breakdown shots (e.g. computed again from the stored choices, see `db.resume_withstand`, `db.resume_breakdown`)."""

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from arccharcalc.features import front_time
from arccharcalc.generator import double_exp_pu
from arccharcalc.pipeline import Breakdown, Withstand
from arccharcalc.plotting import plot_charges, plot_events, plot_qv, plot_two_axes, plot_waveform

# Columns of the exported CSV, in this order, with their units. Given explicitly, because the order of
# the waveforms read from the database is not guaranteed.
CSV_COLUMNS = {
    "t_sync": "us", "u": "kV",
    "i_coarse": "A", "i_fine": "A", "i_c": "A", "i_exc": "A",
    "q_coarse": "uC", "q_fine": "uC", "q_g": "uC", "q_exc": "uC",
    "e_exc": "mJ",
}


def print_run(w: Withstand, breakdowns: list[Breakdown]) -> None:
    """Print the withstand result (Phase A) and, per breakdown shot, Up, tau_B, T1, values at t_sync = 0 and the events."""
    t_w = w.t_sync + w.tau  # back to the withstand's own time axis
    print(f"\n Withstand shot: {w.level}kV/{w.shot}, Up (kV): {w.up:.3f}, tau_A (us): {w.tau:+.4f}")
    print(f"Front time T1 (us): withstand {w.t1:.3f}, "
          f"double exponential {front_time(t_w, w.up * double_exp_pu(t_w), w.up):.3f}")

    for b in breakdowns:
        wf = b.waveforms
        print(f"\nBreakdown shot: {b.level}kV/{b.shot}, Up (kV): {b.up:.3f}, tau_B (us): {b.tau:+.4f}, "
              f"in reference to a Withstand shot {w.level}kV/{w.shot}")
        print("Front time T1 (us): " + ("- (front does not reach 90 %)" if b.t1 is None else f"{b.t1:.3f}"))
        print(f"Coarse current peak (A): {wf['i_coarse'].max():.2f}")
        if "i_fine" in wf:
            print(f"Fine current peak (A): {wf['i_fine'].max():.2f}")

        k0 = np.searchsorted(wf["t_sync"], 0.0)  # sample at t_sync = 0
        print(f"\nC_g (coarse current) = {w.c_g * 1000:.2f} pF")
        print(f"t_sync = 0:  Q {wf['q_coarse'][k0]:.3f}, Q_g {wf['q_g'][k0]:.3f}, Q_exc {wf['q_exc'][k0]:+.3f} uC")
        print(f"t_sync = 0:  I {wf['i_coarse'][k0]:+.3f}, I_c {wf['i_c'][k0]:+.3f}, I_exc {wf['i_exc'][k0]:+.3f} A;  "
              f"peak I_c {wf['i_c'].max():.2f} A")
        print(f"E_exc at t_sync = 0: {wf['e_exc'][k0]:+.4f} mJ")
        for name, ev in b.events.items():
            # Q and Q_g are not stored per event: interpolated on the stored waveforms, like the event values themselves.
            q, q_g = (float(np.interp(ev["t"], wf["t_sync"], wf[x])) for x in ("q_coarse", "q_g"))
            print(f"{name:3s} t_sync {ev['t']:7.3f} us: U {ev['u']:6.1f} kV, I_exc {ev['i_exc']:6.1f} A, "
                  f"Q {q:7.2f} uC, Q_g {q_g:5.2f} uC, Q_exc {ev['q_exc']:7.2f} uC, E_exc {ev['e_exc']:8.1f} mJ")


def plot_run(w: Withstand, breakdowns: list[Breakdown]) -> None:
    """Plot the withstand against the double exponential and, per breakdown shot, the six figures of Phases B, 3 and 4.

    The references are rebuilt from the stored results: double exponential = Up_w * double_exp_pu(t_w),
    u_ref = amplitude * u_w / Up_w. All windows are shown together at the end (the call blocks until they are closed).
    """
    t_w = w.t_sync + w.tau
    """ plot_waveform(w.t_sync, w.u, t_w, w.up * double_exp_pu(t_w),
                  f"Withstand shot {w.level}kV, shot: {w.shot}, Up (kV): {w.up:.3f}, tau_A (us): {w.tau:+.4f}, "
                  "in reference to a perfect double exponential", label_1="Withstand", label_2="Double exponential")
 """
    if w.q is not None:  # runs stored before 2026-11-27 have no withstand charge
        plot_qv(w.t_sync, w.u, w.q, w.c_g, f"Q-V of withstand shot {w.level}kV/{w.shot} (coarse current)")
    for b in breakdowns:
        wf, name = b.waveforms, f"breakdown shot {b.level}kV/{b.shot}"
        t_sync = wf["t_sync"]
        u_ref = b.amplitude * w.u / w.up  # the withstand reference scaled as in process_breakdown
        """ plot_waveform(t_sync, wf["u"], w.t_sync, u_ref,
                      f"Breakdown shot {b.level}kV, shot: {b.shot}, Up (kV): {b.up:.3f}, tau_b (us): {b.tau:+.4f}, "
                      f"in reference to a Withstand shot {w.level}kV/{w.shot}", label_1="Breakdown", label_2="Withstand")
        plot_waveform(t_sync, wf["i_coarse"], t_sync, wf.get("i_fine"), f"Currents, {name}, on t_sync",
                      label_1="Coarse", label_2="Fine", ylabel="Current (A)")
        plot_two_axes(t_sync, wf["i_coarse"], wf["u"], f"Breakdown shot {b.level}kV/{b.shot}, on t_sync",
                      label_left="Current, coarse (A)", label_right="Voltage (kV)") """
        times = {ev_name: ev["t"] for ev_name, ev in b.events.items()}
        plot_events(t_sync, wf["u"], wf["i_exc"], wf["q_exc"], wf["e_exc"], times, f"Events, {name}, on t_sync",
                    window=(min(times.values()) - 0.5, max(times.values()) + 1.0))
        """ plot_waveform(t_sync, wf["i_exc"], t_sync, wf["i_c"], f"Discharge current, {name}, on t_sync",
                      label_1="I_exc = I - I_c", label_2="I_c = C_g * dU_ref/dt", ylabel="Current (A)")
        plot_charges(t_sync, wf["q_coarse"], wf["q_g"], wf["q_exc"], f"Charge, {name}, on t_sync") """
    plt.show()


def _write_csv(path: Path, waveforms: dict[str, np.ndarray], names: list[str]) -> None:
    """Write the named waveforms as columns of one CSV, with a header row "name (unit)"."""
    header = ",".join(f"{n} ({CSV_COLUMNS[n]})" for n in names)
    np.savetxt(path, np.column_stack([waveforms[n] for n in names]), delimiter=",", fmt="%.10g",
               header=header, comments="")  # comments="": no "# " before the header, so Excel reads it as a row


def export_csv(w: Withstand, breakdowns: list[Breakdown], out_dir: Path, name: str) -> list[Path]:
    """Write the computed waveforms of a withstand and its breakdowns to CSV, one file per shot, and return the paths written.

    Format as the raw LeCroy CSVs (`,` separator, `.` decimal), 10 significant digits. Withstand: t_sync, u;
    breakdown: the CSV_COLUMNS it has (no i_fine, q_fine without a fine-scale current). Files `<name>_<level>kV_<shot>[_withstand].csv` in out_dir (created if missing,
    files with the same name are overwritten).
    """
    # shortcut: CSV only for checks in Excel; drop it or move the format to the .toml config if it stays.
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{name}_{w.level}kV_{w.shot:05d}_withstand.csv"
    _write_csv(path, {"t_sync": w.t_sync, "u": w.u}, ["t_sync", "u"])
    paths = [path]
    for b in breakdowns:
        path = out_dir / f"{name}_{b.level}kV_{b.shot:05d}.csv"
        _write_csv(path, b.waveforms, [n for n in CSV_COLUMNS if n in b.waveforms])
        paths.append(path)
    return paths


def shot_columns(shot: Withstand | Breakdown, columns: list[str]) -> dict[str, np.ndarray]:
    """The chosen waveforms (names of CSV_COLUMNS) that this shot has, in CSV_COLUMNS order.

    A withstand has only t_sync, u and q_coarse (none in runs stored before 2026-11-27); a breakdown without a
    fine-scale current has no i_fine, q_fine.
    """
    wf = {"t_sync": shot.t_sync, "u": shot.u, "q_coarse": shot.q} if isinstance(shot, Withstand) else shot.waveforms
    return {n: wf[n] for n in CSV_COLUMNS if n in columns and wf.get(n) is not None}


def file_stem(campaign: str, shot: Withstand | Breakdown) -> str:
    """Start of the exported file names of a shot, e.g. 56-1-2sheds_LI-1.2-50_pos_15.5kV_00001 (+ "_withstand")."""
    return f"{campaign}_{shot.level}kV_{shot.shot:05d}" + ("_withstand" if isinstance(shot, Withstand) else "")


def _positional(x: float) -> str:
    """A number without exponent and with at most 15 decimals, e.g. 0.000000001 (not 1e-09), 48.91820219668384."""
    return np.format_float_positional(x, precision=15, unique=True, trim="-")


def export_txt(shots: list[Withstand | Breakdown], columns: list[str], out_dir: Path, campaign: str) -> list[Path]:
    """Write one point-source file per shot and chosen waveform (not t_sync, the time axis), for ATP-EMTP; return the paths.

    Format as the reference files (`SourceV3_70.txt`): one `(t,value)` per line, t in s, the value in the unit of
    CSV_COLUMNS, CRLF, no header, no line break after the last line. Only t_sync >= 0 (decision 2026-12-17), and one
    last point (t_last + dt, 0) so the source ends at zero. Files `<file_stem>_<name>.txt`, overwritten.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for shot in shots:
        wf = shot_columns(shot, ["t_sync", *columns])
        keep = wf["t_sync"] >= 0.0
        t = wf["t_sync"][keep]
        t = np.append(t, t[-1] + (t[-1] - t[-2])) * 1e-6  # us -> s
        for name in wf:
            if name == "t_sync":
                continue
            y = np.append(wf[name][keep], 0.0)
            path = out_dir / f"{file_stem(campaign, shot)}_{name}.txt"
            with open(path, "w", newline="") as f:  # newline="": write "\r\n" as given, no translation
                f.write("\r\n".join(f"({_positional(a)},{_positional(b)})" for a, b in zip(t, y)))
            paths.append(path)
    return paths
