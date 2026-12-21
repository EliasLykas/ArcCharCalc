import matplotlib.pyplot as plt
import numpy as np
from matplotlib.axes import Axes
from matplotlib.figure import Figure

from arccharcalc.features import cg_fit_window


def _figure(fig: Figure | None, figsize: tuple[float, float]) -> Figure:
    """Return a new pyplot figure if fig is None (CLI), else the given figure cleared (GUI redraw on the same canvas)."""
    if fig is None:
        return plt.figure(figsize=figsize)
    fig.clear()
    return fig


def plot_waveform(
    t_1: np.ndarray,
    v_1: np.ndarray,
    t_2: np.ndarray,
    v_2: np.ndarray | None,
    title: str,
    label_1: str = "1",
    label_2: str = "2",
    ylabel: str = "Amplitude (kV)",
    fig: Figure | None = None,
) -> tuple[Figure, Axes]:
    """Plot two waveforms on the same axes, in different colours.

    v_2 may be None: only the first waveform (e.g. no fine-scale current). Each waveform has its own time axis (µs), because the two are generally
    on different axes (e.g. withstand on t_w - tau_A, breakdown on t).
    Amplitudes are plotted as given, in the unit named by ylabel (default kV). The input arrays are not modified.
    The figure is not shown here: the caller calls plt.show() (see `report.plot_run`).
    fig: draw into this figure (cleared first), e.g. one embedded in the GUI; None makes a new pyplot figure.
    """
    fig = _figure(fig, (10, 5))
    ax = fig.subplots()
    ax.plot(t_1, v_1 , color="C0", label=label_1)
    if v_2 is not None:
        ax.plot(t_2, v_2 , color="C3", label=label_2)
    ax.set_title(title)
    ax.set_xlabel("Time (μs)")
    ax.set_ylabel(ylabel)
    ax.grid(True)
    ax.legend()
    return fig, ax


def plot_charges(
    t: np.ndarray,
    q: np.ndarray,
    q_g: np.ndarray,
    q_exc: np.ndarray,
    title: str,
    window: tuple[float, float] = (-0.5, 6.0),
    fig: Figure | None = None,
) -> tuple[Figure, Axes]:
    """Plot Q (coarse current), Q_g = C_g * U_ref and Q_exc = Q - Q_g (μC) on one time axis t (μs, e.g. t_sync).

    The view starts zoomed on `window` (μs), with the y axis up to 1.2 * max(Q_g) and down to the lowest
    value inside the window (or 0), because after breakdown Q_exc grows to ~1000 times Q_g.
    Not shown here, and `fig` as in plot_waveform.
    """
    fig, ax = plot_waveform(t, q, t, q_g, title, label_1="Q (coarse)", label_2="Q_g = C_g * U_ref",
                            ylabel="Charge (uC)", fig=fig)
    ax.plot(t, q_exc, color="C2", label="Q_exc = Q - Q_g")
    ax.legend()
    lo, hi = window
    inside = (t >= lo) & (t <= hi)
    y = np.concatenate([x[inside] for x in (q, q_g, q_exc)])
    top = 1.2 * q_g.max()
    ax.set_xlim(lo, hi)
    ax.set_ylim(min(y.min(), 0.0) - 0.05 * top, top)
    return fig, ax


def plot_events(
    t: np.ndarray,
    u: np.ndarray,
    i: np.ndarray,
    q: np.ndarray,
    e: np.ndarray,
    events: dict[str, float],
    title: str,
    window: tuple[float, float],
    fig: Figure | None = None,
) -> tuple[Figure, tuple[Axes, Axes]]:
    """Plot U and I (top), Q and E (bottom) around the events, like Figs 3.4-3.5 of Angeli-Knai (2022).

    All waveforms share t (μs, e.g. t_sync). events maps a name (e.g. "fj") to its time (μs):
    each gets a dashed vertical line and a dot on every curve. Only `window` (μs) is shown and
    each y axis is scaled to the data inside it. Not shown here, and `fig` as in plot_waveform.
    """
    lo, hi = window
    inside = (t >= lo) & (t <= hi)
    fig = _figure(fig, (10, 8))
    ax_u, ax_q = fig.subplots(2, 1, sharex=True)
    curves = [
        (ax_u, u, "C0", "U (kV)"),
        (ax_u.twinx(), i, "C3", "I_exc (A)"),  # twinx: second y axis on the right
        (ax_q, q, "C0", "Q_exc (μC)"),
        (ax_q.twinx(), e, "C3", "E_exc (mJ)"),
    ]
    for ax, x, color, label in curves:
        ax.plot(t, x, color=color)
        ax.set_ylabel(label, color=color)
        ax.tick_params(axis="y", colors=color)
        pad = 0.05 * (x[inside].max() - x[inside].min())
        ax.set_ylim(x[inside].min() - pad, x[inside].max() + pad)
        for te in events.values():
            ax.plot(te, np.interp(te, t, x), "o", color=color)
    for ax in (ax_u, ax_q):
        for name, te in events.items():
            ax.axvline(te, linestyle="--", color="gray")
            ax.annotate(name, (te, 1.0), xycoords=("data", "axes fraction"), ha="center", va="bottom")
        ax.grid(True)
    ax_u.set_xlim(lo, hi)
    ax_u.set_title(title, pad=18)
    ax_q.set_xlabel("Time (μs)")
    return fig, (ax_u, ax_q)


def plot_two_axes(
    t: np.ndarray,
    y_left: np.ndarray,
    y_right: np.ndarray,
    title: str,
    label_left: str,
    label_right: str,
    fig: Figure | None = None,
) -> tuple[Figure, Axes, Axes]:
    """Plot two waveforms on one time axis t (µs), each on its own y axis: y_left on the left, y_right on the right.

    For quantities in different units (e.g. current and voltage, current and charge). The labels name the
    quantity and its unit, e.g. "I_exc (A)"; they are used for the y axes and the legend.
    Zero is at the same height on both axes. Returns (fig, ax_left, ax_right). Not shown here, and `fig` as in plot_waveform.
    """
    fig = _figure(fig, (10, 5))
    ax_left = fig.subplots()
    ax_right = ax_left.twinx()  # second y axis on the right, same x axis
    line_left = ax_left.plot(t, y_left, color="C0", label=label_left)
    line_right = ax_right.plot(t, y_right, color="C3", label=label_right)
    ax_left.set_xlabel("Time (μs)")
    ax_left.set_ylabel(label_left, color="C0")
    ax_right.set_ylabel(label_right, color="C3")
    # Put zero at the same height on both axes: give both the same ratio |bottom| / top.
    # Assumes both waves are mainly positive (polarity already applied), so top > 0.
    ratio = max(-ax.get_ylim()[0] / ax.get_ylim()[1] for ax in (ax_left, ax_right))
    for ax in (ax_left, ax_right):
        ax.set_ylim(-ratio * ax.get_ylim()[1], ax.get_ylim()[1])
    ax_left.tick_params(axis="y", colors="C0")
    ax_right.tick_params(axis="y", colors="C3")
    ax_left.set_title(title)
    ax_left.grid(True)
    lines = line_left + line_right  # one legend for the lines of both axes
    ax_left.legend(lines, [line.get_label() for line in lines])
    return fig, ax_left, ax_right


def plot_qv(
    t_sync: np.ndarray, u: np.ndarray, q: np.ndarray, c_g: float, title: str, fig: Figure | None = None
) -> tuple[Figure, Axes]:
    """Plot the Q-V curve of the withstand shot and the fitted line Q = C_g * (U - U(0)), to check C_g by eye.

    t_sync (μs), u (kV, positive) and q (μC) on the same samples; c_g in nF (μC/kV = nF).
    The samples of the fit window (`cg_fit_window`: t_sync >= 0 up to 90 % of Up) are drawn in colour,
    the whole shot in grey under them (before t_sync = 0, Q = 0 while U > 0, so that part is not fitted).
    Not shown here, and `fig` as in plot_waveform.
    """
    window = cg_fit_window(t_sync, u)
    fig = _figure(fig, (7, 6))
    ax = fig.subplots()
    ax.plot(u, q, color="0.6", label="Rest of the shot")
    ax.plot(u[window], q[window], color="C0", label="Fit window (t_sync ≥ 0, to 90 % of Up)")
    u0 = np.interp(0.0, t_sync, u)  # voltage at t_sync = 0, where Q = 0 (as in the fit of process_withstand)
    u_line = np.array([u0, u.max()])
    ax.plot(u_line, c_g * (u_line - u0), color="C3", linestyle="--", label=f"Q = C_g (U - U(0)), C_g = {c_g * 1000:.2f} pF")
    ax.set_title(title)
    ax.set_xlabel("Voltage (kV)")
    ax.set_ylabel("Charge (μC)")
    ax.grid(True)
    ax.legend()
    return fig, ax
