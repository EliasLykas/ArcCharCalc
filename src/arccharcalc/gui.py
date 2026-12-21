"""Tkinter GUI (Phase 7): run a campaign, correct tau_A, C_g, tau_B and the amplitude by hand, see each change at
once, and save it (one analysis per shot, replaced on every Save). Run starts from the saved values of each shot
(`resume_*`), or from the automatic ones (`align_*`) if it was never saved; every click only re-runs
`process_*` (no `match`)."""

import dataclasses
import sqlite3
import tkinter as tk
import traceback
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable

import numpy as np
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.backend_bases import MouseEvent
from matplotlib.figure import Figure
from matplotlib.widgets import MultiCursor

from arccharcalc.db import (
    campaign_channels,
    campaign_polarity,
    connect,
    import_campaign,
    list_campaigns,
    list_shots,
    load_breakdown_choice,
    load_shot,
    load_withstand_choice,
    resume_breakdown,
    resume_withstand,
    save_breakdown,
    save_withstand,
)
from arccharcalc.generator import double_exp_pu
from arccharcalc.io_lecroy import DEFAULT_CHANNELS
from arccharcalc.pipeline import (
    Breakdown,
    Withstand,
    process_breakdown,
    process_withstand,
)
from arccharcalc.plotting import plot_charges, plot_events, plot_qv, plot_two_axes, plot_waveform
from arccharcalc.report import CSV_COLUMNS, export_txt
from arccharcalc.xlsx_export import export_xlsx

# Steps of the arrow buttons, (small, large): tau in μs (0.001 μs = 1 ns = one sample), C_g in nF, amplitude in kV.
TAU_STEPS_US = (0.001, 0.01)
CG_STEPS_NF = (0.0001, 0.001)  # 0.1 pF, 1 pF
AMPLITUDE_STEPS_KV = (0.1, 1.0)

PLOTS_A = ("Withstand vs double exponential", "Q-V (C_g)")
PLOTS_B = ("Voltage vs reference", "Events", "I_exc vs I_c", "Q vs Q_g", "Currents coarse/fine", "Current and voltage",
           "I_exc and Q_exc", "Current and charge (coarse)")

# Tab Events: the rows, 4 per event as (key in Breakdown.events, label, format).
EVENTS = ("fj", "Ip1", "Ip2")  # "li" deferred (draft 1), see pipeline.process_breakdown
# Import: oscilloscope channels to choose from for each role (LeCroy WaveRunner, 4 channels); "none" = not recorded.
CHANNEL_CHOICES = ("C1", "C2", "C3", "C4")
NO_CHANNEL = "none"
ROLE_LABELS = {"u": "Voltage", "i_coarse": "Current, coarse", "i_fine": "Current, fine"}

EVENT_QUANTITIES = (("t", "t (μs)", "{:.4f}"), ("u", "U (kV)", "{:.2f}"), ("i_exc", "I_exc (A)", "{:.2f}"),
                    ("q_exc", "Q_exc (μC)", "{:.3f}"))


@dataclass
class _Shot:
    """One breakdown shot in the GUI: its raw data, the automatic and the current values, and its result."""

    level: str
    number: int
    t: np.ndarray  # μs
    channels: dict[str, np.ndarray]  # V, raw
    amplitude_auto: float  # kV, from align_breakdown
    tau_auto: float  # μs, from align_breakdown (moved with tau_A, see App._set_withstand)
    amplitude: float  # kV, current value (automatic or set by hand)
    tau: float  # μs, current tau_B
    result: Breakdown | None  # None: a value it depends on has changed, process again before use
    saved: tuple[float, float]  # (amplitude, tau_B) as loaded by Run or written by Save; differs = unsaved change


@dataclass
class _Cursor:
    """The moving time cursor of one plot panel: on/off switch, label with the values, and the line drawer."""

    on: tk.BooleanVar
    label: ttk.Label
    lines: MultiCursor | None = None  # made again after every drawing (the axes are new)
    fixed: tuple[float, str] | None = None  # (x, x-axis label) where a click fixed the cursor; None = follows the mouse
    marks: list = dataclasses.field(default_factory=list)  # the fixed vertical lines, one per axis


@dataclass
class _YScale:
    """The y-scale bar of one plot panel: bar position (log10 of the factor), its label, and the factor now applied."""

    exp: tk.DoubleVar  # -1 … 1, factor = 10**exp (×0.1 … ×10, ×1 in the middle)
    label: ttk.Label
    factor: float = 1.0  # the factor the axes are zoomed by now


def _key(level: str, number: int) -> str:
    """Shot name as shown in the GUI, e.g. "15.5/00003"."""
    return f"{level}/{number:05d}"


def _center(win: tk.Misc, width: int, height: int, over: tk.Misc | None = None) -> None:
    """Place a window of width x height pixels at the centre of the screen, or of the window `over` if given."""
    if over is None:
        cx, cy = win.winfo_screenwidth() // 2, win.winfo_screenheight() // 2
    else:
        cx = over.winfo_rootx() + over.winfo_width() // 2  # rootx, rooty: top-left corner on the screen
        cy = over.winfo_rooty() + over.winfo_height() // 2
    win.geometry(f"{width}x{height}+{max(cx - width // 2, 0)}+{max(cy - height // 2, 0)}")  # max: not off the screen


def _manual(value: float, auto: float) -> str:
    """A star if the value was changed by hand. With a tolerance: steps back and forth leave float rounding (~1e-17)."""
    return "" if abs(value - auto) < 1e-9 else " *"


class App:
    """The main window: tabs Data (select, run, save, export, import), Results (table), Phase A (withstand), Phase B (breakdowns) and Events (values at fj, Ip1, Ip2).

    A class, because the window must remember its state (database, results, current values) between clicks.
    """

    def __init__(self, root: tk.Tk, db: Path | None = None) -> None:
        self.root = root
        root.title(f"Arc Characteristics Calculator {version('arccharcalc')}")
        icon = Path(__file__).with_name("arccharcalc.ico")  # only in the app built by packaging/build.ps1
        if icon.is_file():
            root.iconbitmap(icon)
        root.report_callback_exception = self._show_error  # every error of a click goes to a message box
        self.con: sqlite3.Connection | None = None
        # Results of the last Run (None before the first Run).
        self.campaign = ""
        self.polarity = 1
        self.w_raw: tuple[np.ndarray, dict[str, np.ndarray], str, int] | None = None  # t_w, ch_w, level, number
        self.w: Withstand | None = None
        self.tau_a_auto = 0.0
        self.c_g_auto = 0.0
        self.c_g: float | None = None  # nF, set by hand; None = from the Q-V fit
        self.shots: dict[str, _Shot] = {}
        self.w_saved: tuple[float, float] = (0.0, 0.0)  # (tau_A, C_g) as loaded by Run or written by Save
        self.progress: tuple[tk.Toplevel, ttk.Label, ttk.Progressbar] | None = None  # open only during Run or Save

        tabs = ttk.Notebook(root)
        tabs.pack(fill="both", expand=True)
        self.tabs = tabs
        self._build_data_tab(tabs)
        self._build_results_tab(tabs)
        self._build_a_tab(tabs)
        self._build_b_tab(tabs)
        self._build_events_tab(tabs)
        tabs.bind("<<NotebookTabChanged>>", lambda e: self._refresh_current_tab())
        if db is not None:
            self._open_db(db)

    # ----- building the tabs -----

    def _build_data_tab(self, tabs: ttk.Notebook) -> None:
        """Tab Data: database, campaign, import, withstand and breakdown shots, Run, Save, Export."""
        tab = ttk.Frame(tabs, padding=8)
        tabs.add(tab, text="Data")

        row = ttk.Frame(tab)
        row.pack(fill="x")
        ttk.Button(row, text="Open database…", command=self._ask_open_db).pack(side="left")
        ttk.Button(row, text="New database…", command=self._ask_new_db).pack(side="left", padx=4)
        self.db_label = ttk.Label(row, text="no database")
        self.db_label.pack(side="left", padx=8)

        row = ttk.Frame(tab)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text="Campaign").pack(side="left")
        self.campaign_box = ttk.Combobox(row, state="readonly", width=50)
        self.campaign_box.pack(side="left", padx=4)
        self.campaign_box.bind("<<ComboboxSelected>>", lambda e: self._fill_shots())
        self.channels_label = ttk.Label(row, text="")  # channels of the chosen campaign, as stored at import
        self.channels_label.pack(side="left", padx=8)

        # Import settings, chosen before the folder: polarity and the channel of each role (stored per campaign).
        row = ttk.Frame(tab)
        row.pack(fill="x", pady=(0, 4))
        ttk.Label(row, text="Import:  polarity").pack(side="left")
        self.polarity_box = ttk.Combobox(row, state="readonly", width=4, values=("+1", "-1"))
        self.polarity_box.current(0)
        self.polarity_box.pack(side="left", padx=4)
        self.channel_boxes: dict[str, ttk.Combobox] = {}
        for role, label in ROLE_LABELS.items():
            ttk.Label(row, text=label).pack(side="left", padx=(12, 0))
            # only the fine current may be missing (two-channel measurements)
            choices = CHANNEL_CHOICES + ((NO_CHANNEL,) if role == "i_fine" else ())
            box = ttk.Combobox(row, state="readonly", width=5, values=choices)
            box.set(DEFAULT_CHANNELS[role])
            box.pack(side="left", padx=4)
            self.channel_boxes[role] = box
        ttk.Button(row, text="Import campaign folder…", command=self._import).pack(side="left", padx=(12, 0))

        row = ttk.Frame(tab)
        row.pack(fill="x")
        ttk.Label(row, text="Withstand shot").pack(side="left")
        self.withstand_box = ttk.Combobox(row, state="readonly", width=14)
        self.withstand_box.pack(side="left", padx=4)

        row = ttk.Frame(tab)
        row.pack(fill="x", pady=(4, 0))
        ttk.Label(row, text="Breakdown shots (Ctrl/Shift-click to choose several; * = changed by hand, not saved)").pack(side="left")
        ttk.Button(row, text="None", command=lambda: self.shot_list.selection_clear(0, "end")).pack(side="right")
        ttk.Button(row, text="All", command=lambda: self.shot_list.select_set(0, "end")).pack(side="right", padx=4)
        # exportselection=False: the selection stays when another widget (a combobox) selects text
        self.shot_list = tk.Listbox(tab, selectmode="extended", height=10, exportselection=False)
        self.shot_list.pack(fill="x")

        row = ttk.Frame(tab)
        row.pack(fill="x", pady=4)
        ttk.Button(row, text="Run", command=self._run).pack(side="left")
        ttk.Button(row, text="Save", command=self._save).pack(side="left", padx=4)
        ttk.Button(row, text="Export…", command=self._ask_export).pack(side="left")

    def _build_results_tab(self, tabs: ttk.Notebook) -> None:
        """Tab Results: the withstand line and one row per breakdown shot of the last Run, with the current values."""
        tab = ttk.Frame(tabs, padding=8)
        tabs.add(tab, text="Results")
        self.w_label = ttk.Label(tab, text="")
        self.w_label.pack(anchor="w")
        columns = ("shot", "up", "amplitude", "tau_b", "t1", "fj", "Ip1", "Ip2")  # "li" deferred (draft 1)
        headings = ("Shot", "Up (kV)", "Amplitude (kV)", "tau_B (μs)", "T1 (μs)", "fj (μs)", "Ip1 (μs)", "Ip2 (μs)")
        self.table = ttk.Treeview(tab, columns=columns, show="headings", height=10)
        for c, h in zip(columns, headings):
            self.table.heading(c, text=h)
            self.table.column(c, width=105, anchor="e")
        self.table.pack(fill="both", expand=True)
        ttk.Label(tab, text="* = set by hand").pack(anchor="w")

    def _adjuster(
        self, parent: ttk.Frame, label: str, steps: tuple[float, float],
        on_step: Callable[[float], None], on_reset: Callable[[], None],
        on_set: Callable[[float], None], unit: str,
    ) -> ttk.Label:
        """One row "label ◀◀ ◀ ▶ ▶▶ Reset [entry] unit Set value"; returns the label that shows the value.
        The entry takes a value typed in `unit` (Enter or Set); a comma is read as the decimal point."""
        row = ttk.Frame(parent)
        row.pack(anchor="w", pady=2)
        ttk.Label(row, text=label, width=12).pack(side="left")
        small, large = steps
        for text, d in (("◀◀", -large), ("◀", -small), ("▶", small), ("▶▶", large)):
            # d=d: the lambda keeps this loop's d (a bare d would be the last value of the loop for all buttons)
            ttk.Button(row, text=text, width=3, command=lambda d=d: on_step(d)).pack(side="left")
        ttk.Button(row, text="Reset", command=on_reset).pack(side="left", padx=4)
        entry = ttk.Entry(row, width=10)
        entry.pack(side="left")
        ttk.Label(row, text=unit).pack(side="left", padx=(2, 4))

        def typed() -> None:  # not a number: ValueError, shown in a message box
            on_set(float(entry.get().replace(",", ".")))

        entry.bind("<Return>", lambda e: typed())
        ttk.Button(row, text="Set", width=4, command=typed).pack(side="left")
        value = ttk.Label(row, text="")
        value.pack(side="left", padx=8)
        return value

    def _plot_panel(self, parent: ttk.Frame) -> tuple[FigureCanvasTkAgg, NavigationToolbar2Tk, _Cursor, _YScale]:
        """A matplotlib figure inside the tab, with the cursor switch, the y-scale bar and the zoom/pan toolbar under it."""
        canvas = FigureCanvasTkAgg(Figure(figsize=(10, 6)), master=parent)
        row = ttk.Frame(parent)
        row.pack(side="bottom", fill="x")
        cursor = _Cursor(tk.BooleanVar(value=False), ttk.Label(row, text=""))
        ttk.Checkbutton(row, text="Cursor (click: fix / release)", variable=cursor.on,
                        command=lambda: self._attach_cursor(canvas, cursor)).pack(side="left")
        # The y-scale bar on the right, packed before the cursor label so a long label cannot push it out.
        ys = _YScale(tk.DoubleVar(value=0.0), ttk.Label(row, text="×1.00", width=6))
        ttk.Button(row, text="1×", width=3, command=lambda: self._set_y_scale(canvas, ys, 0.0)).pack(side="right")
        ys.label.pack(side="right")
        ttk.Scale(row, from_=-1.0, to=1.0, variable=ys.exp, length=160,
                  command=lambda v: self._set_y_scale(canvas, ys, float(v))).pack(side="right")  # v arrives as text
        ttk.Label(row, text="Y scale").pack(side="right", padx=(16, 2))
        cursor.label.pack(side="left", padx=8)
        toolbar = NavigationToolbar2Tk(canvas, parent, pack_toolbar=False)
        toolbar.pack(side="bottom", fill="x")
        canvas.get_tk_widget().pack(fill="both", expand=True)
        canvas.mpl_connect("motion_notify_event", lambda e: self._cursor_values(e, cursor))
        canvas.mpl_connect("button_press_event", lambda e: self._cursor_click(e, canvas, toolbar, cursor))
        return canvas, toolbar, cursor, ys

    def _reset_y_scale(self, ys: _YScale) -> None:
        """Put the bar back to ×1 without touching the axes (for a view that is not scaled)."""
        ys.exp.set(0.0)
        ys.factor = 1.0
        ys.label.config(text="×1.00")

    def _set_y_scale(self, canvas: FigureCanvasTkAgg, ys: _YScale, exp: float) -> None:
        """Zoom every y axis of the figure to the bar's factor 10**exp, about y = 0 (about the middle if 0 is out of view).
        Only the ratio to the factor already applied is used (×2 → ×4 zooms ×2 more), so the bar works on top of
        the toolbar zoom and of a view kept from another shot."""
        ys.exp.set(exp)
        factor = 10 ** exp
        ratio = factor / ys.factor
        for ax in canvas.figure.axes:
            lo, hi = ax.get_ylim()
            c = 0.0 if min(lo, hi) <= 0 <= max(lo, hi) else (lo + hi) / 2
            ax.set_ylim(c + (lo - c) / ratio, c + (hi - c) / ratio)
        ys.factor = factor
        ys.label.config(text=f"×{factor:.2f}")
        canvas.draw_idle()

    def _cursor_click(self, event: MouseEvent, canvas: FigureCanvasTkAgg, toolbar: NavigationToolbar2Tk,
                      cursor: _Cursor) -> None:
        """Left click on a plot fixes the cursor at the x of the click; the next left click releases it."""
        if cursor.lines is None or event.inaxes is None or event.button != 1 or toolbar.mode != "":
            return  # toolbar.mode != "": zoom or pan is on, the click belongs to the toolbar
        cursor.fixed = None if cursor.fixed is not None else (event.xdata, event.inaxes.get_xlabel())
        self._attach_cursor(canvas, cursor)

    def _attach_cursor(self, canvas: FigureCanvasTkAgg, cursor: _Cursor) -> None:
        """Remove the old cursor line and, if the switch is on, put a new one on every axis of the figure."""
        if cursor.lines is not None:
            cursor.lines.disconnect()
            for line in cursor.lines.vlines:
                if line.axes is not None:  # still in the figure (fig.clear() already removed it on a redraw)
                    line.remove()
            cursor.lines = None
        for mark in cursor.marks:
            if mark.axes is not None:
                mark.remove()
        cursor.marks = []
        cursor.label.config(text="")
        if not cursor.on.get():
            cursor.fixed = None
        if cursor.on.get() and canvas.figure.axes:
            # useblit: move only the line, do not redraw the 50 000-point curves at every mouse move
            cursor.lines = MultiCursor(None, canvas.figure.axes, useblit=True, horizOn=False, color="k", lw=0.8)
            if cursor.fixed is not None:
                x, xlabel = cursor.fixed
                cursor.lines.active = False  # the moving line stops following the mouse
                cursor.marks = [ax.axvline(x, color="k", lw=0.8) for ax in canvas.figure.axes]
                cursor.label.config(text="Fixed: " + self._values_at(canvas.figure, x, xlabel))
        canvas.draw_idle()

    def _cursor_values(self, event: MouseEvent, cursor: _Cursor) -> None:
        """Show the value of every curve of the figure at the x (time) of the mouse, unless the cursor is fixed."""
        if cursor.lines is None or cursor.fixed is not None or event.inaxes is None:
            return
        cursor.label.config(text=self._values_at(event.canvas.figure, event.xdata, event.inaxes.get_xlabel()))

    def _values_at(self, fig: Figure, x: float, xlabel: str) -> str:
        """The value of every curve of the figure at x, as one line of text."""
        parts = [f"{xlabel or 'x'} = {x:.4f}"]
        for ax in fig.axes:
            for line in ax.get_lines():
                xd, yd = np.asarray(line.get_xdata()), np.asarray(line.get_ydata())
                # only curves along x: no markers (events), no vertical lines, x inside the curve
                if line.get_linestyle() == "None" or len(xd) < 3 or not xd[0] <= x <= xd[-1]:
                    continue
                name = line.get_label()
                if name.startswith("_"):  # no legend label (Events plot): use the y-axis label
                    name = ax.get_ylabel()
                parts.append(f"{name}: {np.interp(x, xd, yd):.4g}")
        return "   ".join(parts)

    def _build_a_tab(self, tabs: ttk.Notebook) -> None:
        """Tab Phase A: tau_A and C_g of the withstand shot."""
        tab = ttk.Frame(tabs, padding=8)
        tabs.add(tab, text="Phase A (withstand)")
        row = ttk.Frame(tab)
        row.pack(anchor="w")
        ttk.Label(row, text="Plot").pack(side="left")
        self.plot_a = ttk.Combobox(row, state="readonly", values=PLOTS_A, width=35)
        self.plot_a.current(0)
        self.plot_a.pack(side="left", padx=4)
        self.plot_a.bind("<<ComboboxSelected>>", lambda e: self._draw_a(keep_view=False))
        self.tau_a_label = self._adjuster(tab, "tau_A", TAU_STEPS_US, self._step_tau_a, self._reset_tau_a,
                                          self._set_tau_a, "μs")
        self.cg_label = self._adjuster(tab, "C_g", CG_STEPS_NF, self._step_cg, self._reset_cg,
                                       lambda v: self._set_cg(v / 1000), "pF")  # typed in pF, kept in nF
        self.canvas_a, self.toolbar_a, self.cursor_a, self.yscale_a = self._plot_panel(tab)

    def _build_b_tab(self, tabs: ttk.Notebook) -> None:
        """Tab Phase B: tau_B and amplitude of each breakdown shot."""
        tab = ttk.Frame(tabs, padding=8)
        tabs.add(tab, text="Phase B (breakdown)")
        row = ttk.Frame(tab)
        row.pack(anchor="w")
        ttk.Label(row, text="Shot").pack(side="left")
        self.shot_box = ttk.Combobox(row, state="readonly", width=14)
        self.shot_box.pack(side="left", padx=4)
        # keep_view=True: another shot on the same plot keeps the zoom, the y scale and the fixed cursor
        self.shot_box.bind("<<ComboboxSelected>>", lambda e: self._draw_b(keep_view=True))
        ttk.Label(row, text="Plot").pack(side="left", padx=(16, 0))
        self.plot_b = ttk.Combobox(row, state="readonly", values=PLOTS_B, width=25)
        self.plot_b.current(0)
        self.plot_b.pack(side="left", padx=4)
        self.plot_b.bind("<<ComboboxSelected>>", lambda e: self._draw_b(keep_view=False))
        # Only the charge plot starts zoomed in (0-6 μs, see plot_charges); Home of the toolbar returns to that zoom.
        self.full_view_b = ttk.Button(row, text="Full view", command=self._full_view_b, state="disabled")
        self.full_view_b.pack(side="left", padx=4)
        self.tau_b_label = self._adjuster(tab, "tau_B", TAU_STEPS_US, self._step_tau_b, self._reset_tau_b,
                                          self._set_tau_b, "μs")
        self.amp_label = self._adjuster(tab, "Amplitude", AMPLITUDE_STEPS_KV, self._step_amplitude,
                                        self._reset_amplitude, self._set_amplitude, "kV")
        self.canvas_b, self.toolbar_b, self.cursor_b, self.yscale_b = self._plot_panel(tab)

    def _build_events_tab(self, tabs: ttk.Notebook) -> None:
        """Tab Events: t, U, I_exc and Q_exc at fj, Ip1 and Ip2; one row per quantity, one column per shot,
        as in the reference Excel. The shot columns are made in _refresh_events (they change with every Run)."""
        tab = ttk.Frame(tabs, padding=8)
        tabs.add(tab, text="Events")
        self.events_table = ttk.Treeview(tab, show="headings", height=len(EVENTS) * len(EVENT_QUANTITIES))
        scroll = ttk.Scrollbar(tab, orient="horizontal", command=self.events_table.xview)
        self.events_table.config(xscrollcommand=scroll.set)
        scroll.pack(side="bottom", fill="x")
        self.events_table.pack(fill="both", expand=True)
        ttk.Label(tab, text="- = event not found in this shot").pack(anchor="w")

    # ----- errors, busy cursor, progress window -----

    def _show_error(self, exc: type[BaseException], value: BaseException, tb: object) -> None:
        """Show an error of any click in a message box; the full traceback goes to the console."""
        traceback.print_exception(exc, value, tb)
        self._close_progress()
        self.root.config(cursor="")
        messagebox.showerror("Error", f"{exc.__name__}: {value}")

    def _busy(self, on: bool) -> None:
        """Hourglass cursor while a slow step (Run, Save, Import) runs; the window does not respond meanwhile."""
        self.root.config(cursor="watch" if on else "")
        self.root.update_idletasks()  # show the cursor now, before the slow step starts

    def _show_progress(self, title: str, text: str, done: int, total: int) -> None:
        """Run, Save, Import: show `done` of `total` steps and the step starting now, in a small window made on the first
        call (with this title, at the centre of the main window)."""
        if self.progress is None:
            win = tk.Toplevel(self.root)
            win.title(title)
            win.transient(self.root)  # stays above the main window
            win.resizable(False, False)
            win.protocol("WM_DELETE_WINDOW", lambda: None)  # × does nothing: it closes by itself when Run ends
            label = ttk.Label(win, width=40)
            label.pack(padx=12, pady=(12, 4))
            bar = ttk.Progressbar(win, length=300, maximum=total)
            bar.pack(padx=12, pady=(0, 12))
            win.update_idletasks()  # lay it out first, so that its size is known
            _center(win, win.winfo_reqwidth(), win.winfo_reqheight(), over=self.root)
            win.grab_set()  # clicks on the main window are ignored meanwhile (no second Run)
            self.progress = (win, label, bar)
        win, label, bar = self.progress
        label.config(text=f"{text}  ({done}/{total})")
        bar.config(value=done)
        win.update()  # draw it now: Run does not return to the event loop until it ends

    def _close_progress(self) -> None:
        """Close the progress window of Run, Save or Import, if open (also after an error)."""
        if self.progress is not None:
            self.progress[0].destroy()  # destroying the window also releases its grab
            self.progress = None

    # ----- Data tab -----

    def _ask_open_db(self) -> None:
        """Choose an existing database file."""
        path = filedialog.askopenfilename(title="Open database", filetypes=[("SQLite", "*.sqlite"), ("All files", "*")])
        if path:
            self._open_db(Path(path))

    def _ask_new_db(self) -> None:
        """Choose a name for a new, empty database file (then import a campaign into it)."""
        path = filedialog.asksaveasfilename(title="New database", defaultextension=".sqlite",
                                            filetypes=[("SQLite", "*.sqlite")])
        if path:
            self._open_db(Path(path))

    def _open_db(self, path: Path) -> None:
        """Connect to the database and list its campaigns."""
        con = connect(path)
        if self.con is not None:
            self.con.close()
        self.con = con
        self.db_label.config(text=str(path))
        self._fill_campaigns()

    def _fill_campaigns(self) -> None:
        """Fill the campaign list from the database and select the first campaign."""
        campaigns = list_campaigns(self.con)
        self.campaign_box.config(values=campaigns)
        if campaigns:
            self.campaign_box.current(0)
        self._fill_shots()

    def _fill_shots(self) -> None:
        """Fill the withstand and breakdown lists of the chosen campaign; all breakdown shots selected."""
        self.withstand_keys: list[tuple[str, int]] = []
        self.breakdown_keys: list[tuple[str, int]] = []
        self.channels_label.config(text="")
        if self.campaign_box.get():
            for level, number, is_w in list_shots(self.con, self.campaign_box.get()):
                (self.withstand_keys if is_w else self.breakdown_keys).append((level, number))
            channels = campaign_channels(self.con, self.campaign_box.get())
            self.channels_label.config(text="Channels:  " + ",  ".join(
                f"{ROLE_LABELS[role]} {name or NO_CHANNEL}" for role, name in channels.items()))
        self.withstand_box.config(values=[_key(*k) for k in self.withstand_keys])
        if self.withstand_keys:
            self.withstand_box.current(0)
        else:
            self.withstand_box.set("")
        self._fill_shot_list()
        self.shot_list.select_set(0, "end")

    def _unsaved(self, key: str) -> bool:
        """True if the shot of the last Run was changed by hand (its amplitude or tau_B, or tau_A or C_g of the withstand)
        since Run loaded it or Save wrote it."""
        s = self.shots.get(key)
        if s is None or self.w is None or self.campaign != self.campaign_box.get():
            return False
        return any(_manual(a, b) for a, b in ((s.amplitude, s.saved[0]), (s.tau, s.saved[1]),
                                               (self.w.tau, self.w_saved[0]), (self.w.c_g, self.w_saved[1])))

    def _fill_shot_list(self) -> None:
        """Write the breakdown shot names, with * if changed by hand and not saved. Only rows whose text changes are
        written again, so the selection and the scroll position stay as they are."""
        for i, k in enumerate(self.breakdown_keys):
            text = f"{_key(*k)}{' *' if self._unsaved(_key(*k)) else ''}"
            if i < self.shot_list.size() and self.shot_list.get(i) == text:
                continue
            selected = self.shot_list.selection_includes(i)
            self.shot_list.delete(i)  # no-op past the end (a new list)
            self.shot_list.insert(i, text)
            if selected:
                self.shot_list.select_set(i)
        self.shot_list.delete(len(self.breakdown_keys), "end")  # rows of a previous, longer list

    def _chosen(self) -> list[tuple[str, int]]:
        """(level, number) of the selected breakdown shots, in list order; ValueError if none."""
        chosen = [self.breakdown_keys[i] for i in self.shot_list.curselection()]
        if not chosen:
            raise ValueError("Choose at least one breakdown shot")
        return chosen

    def _import(self) -> None:
        """Copy a campaign folder (raw CSVs, only read) into the open database, with the chosen polarity and channels."""
        if self.con is None:
            raise ValueError("Open or create a database first")
        folder = filedialog.askdirectory(title="Campaign folder (the raw CSVs are only read)")
        if not folder:
            return
        channels = {role: (None if box.get() == NO_CHANNEL else box.get()) for role, box in self.channel_boxes.items()}
        new, skipped, bad = import_campaign(self.con, Path(folder), int(self.polarity_box.get()), channels,
                                       progress=lambda text, done, total: self._show_progress("Import", text, done, total))
        self._close_progress()
        self._fill_campaigns()
        self.campaign_box.set(Path(folder).name)
        self._fill_shots()
        text = f"Imported {new} new shots, skipped {skipped} already in the database"
        if bad:  # badly saved shots: name them, so nothing is lost silently
            text += f"\n\nLeft out {len(bad)}:\n" + "\n".join(bad[:20]) + ("\n..." if len(bad) > 20 else "")
        messagebox.showinfo("Import", text)

    def _run(self) -> None:
        """Phase A once, then for each chosen breakdown shot Phase B and 3-4, with the automatic values."""
        if self.con is None or not self.withstand_box.get():
            raise ValueError("Open a database and choose a campaign with a withstand shot first")
        chosen = self._chosen()
        campaign = self.campaign_box.get()
        polarity = campaign_polarity(self.con, campaign)
        w_level, w_number = self.withstand_keys[self.withstand_box.current()]

        self._busy(True)
        total = len(chosen) + 2  # withstand, each shot, drawing
        self._show_progress("Run", f"Withstand {_key(w_level, w_number)}", 0, total)
        t_w, ch_w = load_shot(self.con, campaign, w_level, w_number)
        w, tau_a_auto, c_g_auto = resume_withstand(self.con, campaign, w_level, w_number, polarity)  # saved or automatic
        shots, failed, stale = {}, [], []
        for i, (level, number) in enumerate(chosen, start=1):
            self._show_progress("Run", f"Shot {_key(level, number)}", i, total)
            t, channels = load_shot(self.con, campaign, level, number)
            try:
                result, amplitude_auto, tau_auto, old = resume_breakdown(self.con, campaign, level, number, polarity, w)
            except ValueError as e:  # e.g. no current peak: skip this shot, keep the others
                failed.append(f"{_key(level, number)}: {e}")
                continue
            if old:
                stale.append(_key(level, number))
            shots[_key(level, number)] = _Shot(level, number, t, channels, amplitude_auto, tau_auto,
                                               result.amplitude, result.tau, result, (result.amplitude, result.tau))
        self._busy(False)

        # Only now replace the old results: a failed Run leaves them as they were.
        self.campaign, self.polarity = campaign, polarity
        self.w_raw = (t_w, ch_w, w_level, w_number)
        self.w, self.tau_a_auto, self.c_g_auto = w, tau_a_auto, c_g_auto
        self.w_saved = (w.tau, w.c_g)
        self.c_g = w.c_g if _manual(w.c_g, c_g_auto) else None  # None: C_g follows the Q-V fit when tau_A changes
        self.shots = shots
        self.shot_box.config(values=list(shots))
        if shots:
            self.shot_box.current(0)
        else:
            self.shot_box.set("")  # else the box keeps the old run's key, which is not in self.shots
        self._show_progress("Run", "Drawing the plots", total - 1, total)
        self._fill_shot_list()
        self._refresh_table()
        self._draw_a(keep_view=False)
        self._draw_b(keep_view=False)
        self._close_progress()
        if failed:
            messagebox.showwarning("Run", "Skipped:\n" + "\n".join(failed))
        if stale:
            messagebox.showwarning("Run", "Saved before tau_A or C_g of the withstand changed (tau_B moved with tau_A);"
                                          " press Save to update them:\n" + "\n".join(stale))

    def _result(self, s: _Shot) -> Breakdown:
        """The result of a shot with its current values; processed again only if something changed."""
        if s.result is None:
            s.result = self._process(s, s.amplitude, s.tau)
        return s.result

    def _try_result(self, s: _Shot) -> Breakdown | str:
        """As _result, but the error text if the shot cannot be processed with its current values (e.g. after a change
        of tau_A), so that one shot does not stop the others."""
        try:
            return self._result(s)
        except ValueError as e:
            return str(e)

    def _process(self, s: _Shot, amplitude: float, tau_b: float) -> Breakdown:
        """process_breakdown of one shot against the current withstand, for the given amplitude and tau_B."""
        return process_breakdown(s.t, s.channels, s.level, s.number, self.polarity, self.w, amplitude, tau_b)

    def _refresh_table(self) -> None:
        """Show the withstand line and one table row per breakdown shot, with the current values."""
        self.table.delete(*self.table.get_children())
        w = self.w
        if w is None:
            return
        self.w_label.config(text=(
            f"Withstand {_key(w.level, w.shot)}: Up {w.up:.3f} kV, T1 {w.t1:.3f} μs, "
            f"tau_A {w.tau:+.4f} μs{_manual(w.tau, self.tau_a_auto)}, C_g {w.c_g * 1000:.2f} pF{_manual(w.c_g, self.c_g_auto)}"
        ))
        self._busy(True)  # shots changed by tau_A or C_g are processed again here
        for key, s in self.shots.items():
            b = self._try_result(s)
            if isinstance(b, str):  # the reason is shown when the shot is chosen on the Phase B tab
                self.table.insert("", "end", values=(key, "failed", *["-"] * 6))
                continue

            def ev(name: str) -> str:
                """Time of event `name` as table text, or '-' if the shot has none."""
                return f"{b.events[name]['t']:.4f}" if name in b.events else "-"

            self.table.insert("", "end", values=(
                key, f"{b.up:.3f}", f"{b.amplitude:.3f}{_manual(s.amplitude, s.amplitude_auto)}",
                f"{b.tau:+.4f}{_manual(s.tau, s.tau_auto)}", "-" if b.t1 is None else f"{b.t1:.3f}",
                ev("fj"), ev("Ip1"), ev("Ip2"),
            ))
        self._busy(False)

    def _save(self) -> None:
        """Store the withstand and the chosen breakdown shots of the last Run with their current and automatic values
        (one transaction). A shot saved before is replaced."""
        if self.w is None:
            raise ValueError("Nothing to save: press Run first")
        chosen = {_key(*k) for k in self._chosen()}
        shots = {key: s for key, s in self.shots.items() if key in chosen}
        if not shots:
            raise ValueError("None of the chosen shots was in the last Run: press Run first")
        self._busy(True)
        total = len(shots) + 1  # each shot, writing
        results, failed = [], []  # process changed shots before the transaction
        for i, (key, s) in enumerate(shots.items()):
            self._show_progress("Save", f"Shot {key}", i, total)
            b = self._try_result(s)
            if isinstance(b, str):
                failed.append(f"{key}: {b}")
            else:
                results.append((s, b))
        if not results:
            raise ValueError("Nothing saved:\n" + "\n".join(failed))
        self._show_progress("Save", "Writing to the database", total - 1, total)
        with self.con:  # all or nothing
            save_withstand(self.con, self.campaign, self.w, self.tau_a_auto, self.c_g_auto)
            for s, b in results:
                save_breakdown(self.con, self.campaign, self.w, b, s.amplitude_auto, s.tau_auto)
        self.w_saved = (self.w.tau, self.w.c_g)
        for s, _ in results:
            s.saved = (s.amplitude, s.tau)
        self._close_progress()
        self._busy(False)
        self._fill_shot_list()
        messagebox.showinfo("Save", f"Saved the withstand and {len(results)} shots (replacing what was saved before).\n"
                                    f"Show them with: uv run arccharcalc show <database> {self.campaign}")
        if failed:
            messagebox.showwarning("Save", "Not saved:\n" + "\n".join(failed))

    def _ask_export(self) -> None:
        """Button Export…: a small window to choose the waveforms, the withstand and the format, then _export."""
        if self.con is None or not self.withstand_box.get():
            raise ValueError("Open a database and choose a campaign with a withstand shot first")
        self._chosen()  # ValueError now, before the window opens, if nothing is chosen
        win = tk.Toplevel(self.root)
        win.title("Export")
        win.transient(self.root)
        win.resizable(False, False)
        ttk.Label(win, text="Waveforms (t_sync is always the time axis)").pack(anchor="w", padx=12, pady=(12, 4))
        names = {n: tk.BooleanVar(win, value=True) for n in CSV_COLUMNS}
        for n, var in names.items():
            box = ttk.Checkbutton(win, text=f"{n} ({CSV_COLUMNS[n]})", variable=var)
            box.pack(anchor="w", padx=24)
            if n == "t_sync":
                box.state(["disabled"])
        with_w = tk.BooleanVar(win, value=False)
        ttk.Checkbutton(win, text="Include the withstand shot (t_sync, u, q_coarse)", variable=with_w).pack(
            anchor="w", padx=12, pady=(8, 0))
        fmt = tk.StringVar(win, value="xlsx")
        row = ttk.Frame(win)
        row.pack(anchor="w", padx=12, pady=8)
        ttk.Label(row, text="Format").pack(side="left")
        ttk.Radiobutton(row, text=".xlsx (one per shot)", variable=fmt, value="xlsx").pack(side="left", padx=8)
        ttk.Radiobutton(row, text=".txt (ATP, one per shot and waveform, t_sync ≥ 0)", variable=fmt, value="txt").pack(side="left")

        def go() -> None:
            """Export… pressed: read the choices, close this window, then export."""
            chosen = [n for n, var in names.items() if var.get()]
            if fmt.get() == "txt" and chosen == ["t_sync"]:
                raise ValueError("Tick at least one waveform besides t_sync")
            choices = (chosen, fmt.get(), with_w.get())
            win.destroy()
            self._export(*choices)

        row = ttk.Frame(win)
        row.pack(fill="x", padx=12, pady=(0, 12))
        ttk.Button(row, text="Cancel", command=win.destroy).pack(side="right")
        ttk.Button(row, text="Export…", command=go).pack(side="right", padx=4)
        win.update_idletasks()
        _center(win, win.winfo_reqwidth(), win.winfo_reqheight(), over=self.root)
        win.grab_set()  # the main window waits until this one closes

    def _export(self, columns: list[str], fmt: str, with_withstand: bool) -> None:
        """Export what is SAVED in the database for the chosen shots (computed again from the stored choices, as
        `arccharcalc export`). Unsaved shots are left out and unsaved changes ignored, after a warning."""
        campaign = self.campaign_box.get()
        polarity = campaign_polarity(self.con, campaign)
        w_level, w_number = self.withstand_keys[self.withstand_box.current()]
        unsaved, changed = [], []
        for level, number in self._chosen():
            choice = load_breakdown_choice(self.con, campaign, level, number)
            if choice is None or (choice.w_level, choice.w_shot) != (w_level, w_number):
                unsaved.append((level, number))
            elif self._unsaved(_key(level, number)):
                changed.append((level, number))
        saved = [k for k in self._chosen() if k not in unsaved]
        text = ""
        if with_withstand and load_withstand_choice(self.con, campaign, w_level, w_number) is None:
            text += f"Withstand {_key(w_level, w_number)} was never saved: its automatic values are exported.\n\n"
        if unsaved:
            text += (f"Not saved against withstand {_key(w_level, w_number)}, left out:\n"
                     + "\n".join(_key(*k) for k in unsaved) + "\n\n")
        if changed:
            text += "Changed by hand but not saved; the SAVED values are exported:\n" + "\n".join(_key(*k) for k in changed) + "\n\n"
        if not saved and not with_withstand:
            raise ValueError(text + "Nothing to export: press Save first")
        if text and not messagebox.askokcancel("Export", text + "Continue?"):
            return
        folder = filedialog.askdirectory(title="Export folder (files with the same name are overwritten)")
        if not folder:
            return

        export = export_xlsx if fmt == "xlsx" else export_txt
        self._busy(True)
        total = len(saved) + 1  # withstand, each shot
        self._show_progress("Export", f"Withstand {_key(w_level, w_number)}", 0, total)
        w = resume_withstand(self.con, campaign, w_level, w_number, polarity)[0]  # saved, or automatic if never saved
        paths = export([w], columns, Path(folder), campaign) if with_withstand else []
        for i, (level, number) in enumerate(saved, start=1):
            self._show_progress("Export", f"Shot {_key(level, number)}", i, total)
            b = resume_breakdown(self.con, campaign, level, number, polarity, w)[0]
            paths += export([b], columns, Path(folder), campaign)
        self._close_progress()
        self._busy(False)
        messagebox.showinfo("Export", f"Wrote {len(paths)} files to\n{folder}")

    def _refresh_current_tab(self) -> None:
        """Bring the tab just opened up to date (values may have changed on another tab)."""
        tab = self.tabs.index("current")
        if tab == 1:
            self._refresh_table()
        elif tab == 2:
            self._draw_a(keep_view=True)
        elif tab == 3:
            self._draw_b(keep_view=True)
        elif tab == 4:
            self._refresh_events()

    def _refresh_events(self) -> None:
        """Fill the Events tab with the current values of every shot (manual corrections included)."""
        table = self.events_table
        table.delete(*table.get_children())
        self._busy(True)  # shots changed on another tab are processed again here
        results = {key: self._try_result(s) for key, s in self.shots.items()}
        self._busy(False)
        ids = [f"s{i}" for i in range(len(results))]  # plain column ids; the shot name goes in the heading
        table.config(columns=("quantity", *ids))
        table.heading("quantity", text="Quantity")
        table.column("quantity", width=130, anchor="w", stretch=False)
        for col, key in zip(ids, results):
            table.heading(col, text=key)
            table.column(col, width=100, anchor="e", stretch=False)
        for name in EVENTS:
            for q, label, fmt in EVENT_QUANTITIES:
                cells = [fmt.format(b.events[name][q]) if not isinstance(b, str) and name in b.events else "-" for b in results.values()]
                table.insert("", "end", values=(f"{name} {label}", *cells))

    # ----- drawing -----

    def _redraw(self, canvas: FigureCanvasTkAgg, toolbar: NavigationToolbar2Tk, cursor: _Cursor, ys: _YScale,
                draw: Callable[[Figure], None], keep_view: bool) -> None:
        """Draw again into the same figure; keep_view keeps the zoom of every axis, the y scale and the fixed cursor
        (same plot, new value or another shot)."""
        fig = canvas.figure
        view = [(ax.get_xlim(), ax.get_ylim()) for ax in fig.axes]
        draw(fig)
        toolbar.update()  # forget the zoom history of the old axes...
        toolbar.push_current()  # ...and make the full view of the new drawing the "Home" view
        if keep_view and len(view) == len(fig.axes):
            for ax, (x, y) in zip(fig.axes, view):
                ax.set_xlim(x)
                ax.set_ylim(y)  # the kept view already holds the y scale
        else:  # a fresh view: the bar back to ×1 (nothing to apply, the new axes are not scaled)
            self._reset_y_scale(ys)
        if not keep_view:
            cursor.fixed = None  # another plot: the fixed x may mean nothing there
        self._attach_cursor(canvas, cursor)  # the cursor on the new axes; also draws the canvas

    def _draw_a(self, keep_view: bool) -> None:
        """Phase A tab: values of tau_A, C_g and the chosen plot of the withstand."""
        w = self.w
        if w is None:
            return
        self.tau_a_label.config(text=f"{w.tau:+.4f} μs (auto {self.tau_a_auto:+.4f}){_manual(w.tau, self.tau_a_auto)}")
        self.cg_label.config(text=f"{w.c_g * 1000:.2f} pF (auto {self.c_g_auto * 1000:.2f}){_manual(w.c_g, self.c_g_auto)}")

        def draw(fig: Figure) -> None:
            name = _key(w.level, w.shot)
            if self.plot_a.get() == "Q-V (C_g)":
                plot_qv(w.t_sync, w.u, w.q, w.c_g, f"Q-V of withstand shot {name} (coarse current)", fig=fig)
            else:  # as in report.plot_run
                t_w = w.t_sync + w.tau
                plot_waveform(w.t_sync, w.u, t_w, w.up * double_exp_pu(t_w),
                              f"Withstand shot {name}, Up (kV): {w.up:.3f}, tau_A (us): {w.tau:+.4f}",
                              label_1="Withstand", label_2="Double exponential", fig=fig)

        self._redraw(self.canvas_a, self.toolbar_a, self.cursor_a, self.yscale_a, draw, keep_view)

    def _full_view_b(self) -> None:
        """Phase B plot: show all the data of every curve (the whole recording); the y-scale bar back to ×1."""
        for ax in self.canvas_b.figure.axes:
            ax.relim()  # measure the data limits again...
            ax.autoscale()  # ...and fit the view to them (x and y)
        self._reset_y_scale(self.yscale_b)
        self.canvas_b.draw_idle()

    def _draw_b(self, keep_view: bool) -> None:
        """Phase B tab: values of tau_B, amplitude and the chosen plot of the chosen shot."""
        if self.w is None or not self.shot_box.get():
            return
        s = self.shots[self.shot_box.get()]
        b, w = self._result(s), self.w
        self.full_view_b.config(state="normal" if self.plot_b.get() == "Q vs Q_g" else "disabled")
        self.tau_b_label.config(text=f"{s.tau:+.4f} μs (auto {s.tau_auto:+.4f}){_manual(s.tau, s.tau_auto)}")
        self.amp_label.config(text=f"{s.amplitude:.2f} kV (auto {s.amplitude_auto:.2f}){_manual(s.amplitude, s.amplitude_auto)}")

        def draw(fig: Figure) -> None:  # the same plots as report.plot_run
            wf, name, kind = b.waveforms, f"breakdown shot {_key(b.level, b.shot)}", self.plot_b.get()
            t_sync = wf["t_sync"]
            if kind == "Voltage vs reference":
                plot_waveform(t_sync, wf["u"], w.t_sync, b.amplitude * w.u / w.up,
                              f"{name}, Up (kV): {b.up:.3f}, tau_B (us): {b.tau:+.4f}",
                              label_1="Breakdown", label_2="Withstand (scaled)", fig=fig)
            elif kind == "Events":
                times = {n: ev["t"] for n, ev in b.events.items()}
                plot_events(t_sync, wf["u"], wf["i_exc"], wf["q_exc"], wf["e_exc"], times, f"Events, {name}",
                            window=(min(times.values()) - 0.5, max(times.values()) + 1.0), fig=fig)
            elif kind == "I_exc vs I_c":
                plot_waveform(t_sync, wf["i_exc"], t_sync, wf["i_c"], f"Discharge current, {name}",
                              label_1="I_exc = I - I_c", label_2="I_c = C_g * dU_ref/dt", ylabel="Current (A)", fig=fig)
            elif kind == "Q vs Q_g":
                plot_charges(t_sync, wf["q_coarse"], wf["q_g"], wf["q_exc"], f"Charge, {name}", fig=fig)
            elif kind == "Currents coarse/fine":  # only the coarse one if the campaign has no fine channel
                plot_waveform(t_sync, wf["i_coarse"], t_sync, wf.get("i_fine"), f"Currents, {name}",
                              label_1="Coarse", label_2="Fine", ylabel="Current (A)", fig=fig)
            elif kind == "I_exc and Q_exc":
                plot_two_axes(t_sync, wf["i_exc"], wf["q_exc"], f"Discharge current and charge, {name}",
                              label_left="I_exc (A)", label_right="Q_exc (μC)", fig=fig)
            elif kind == "Current and charge (coarse)":
                plot_two_axes(t_sync, wf["i_coarse"], wf["q_coarse"], f"Total current and charge, {name}",
                              label_left="I coarse (A)", label_right="Q coarse (μC)", fig=fig)
            else:
                plot_two_axes(t_sync, wf["i_coarse"], wf["u"], name, label_left="Current, coarse (A)", label_right="Voltage (kV)", fig=fig)

        self._redraw(self.canvas_b, self.toolbar_b, self.cursor_b, self.yscale_b, draw, keep_view)

    # ----- the arrow buttons: compute first, then store, so a failed step changes nothing -----

    def _withstand(self, tau_a: float, c_g: float | None) -> Withstand:
        """The withstand result for this tau_A, with C_g set by hand (or from the Q-V fit if None)."""
        w = process_withstand(*self.w_raw, self.polarity, tau_a)  # *: unpack (t_w, ch_w, level, number) as arguments
        self.c_g_auto = w.c_g  # the fit window starts at t_sync = 0, so the automatic C_g changes with tau_A
        return w if c_g is None else dataclasses.replace(w, c_g=c_g)

    def _set_withstand(self, w: Withstand, c_g: float | None) -> None:
        """Use a new withstand result. Every tau_B moves with tau_A, so each shot stays where it was on the
        reference; every breakdown is processed again when next needed."""
        shift = w.tau - self.w.tau
        for s in self.shots.values():
            s.tau += shift
            s.tau_auto += shift  # the automatic tau_B against the moved reference
            s.saved = (s.saved[0], s.saved[1] + shift)  # so is the saved one: the change shows as tau_A, not tau_B
            s.result = None
        self.w, self.c_g = w, c_g
        self._fill_shot_list()
        self._draw_a(keep_view=True)

    def _step_tau_a(self, d: float) -> None:
        """Arrow button: move tau_A by d (us)."""
        if self.w is not None:
            self._set_withstand(self._withstand(self.w.tau + d, self.c_g), self.c_g)

    def _set_tau_a(self, tau_a: float) -> None:
        """Typed value: set tau_A (us)."""
        if self.w is not None:
            self._set_withstand(self._withstand(tau_a, self.c_g), self.c_g)

    def _reset_tau_a(self) -> None:
        """Reset tau_A to the automatic value."""
        if self.w is not None:
            self._set_withstand(self._withstand(self.tau_a_auto, self.c_g), self.c_g)

    def _step_cg(self, d: float) -> None:
        """Arrow button: change C_g by d (nF)."""
        if self.w is not None:
            self._set_cg(self.w.c_g + d)

    def _set_cg(self, c_g: float) -> None:
        """C_g in nF, set by hand."""
        if self.w is None:
            return
        if c_g <= 0:
            raise ValueError("C_g must stay positive")
        self._set_withstand(dataclasses.replace(self.w, c_g=c_g), c_g)

    def _reset_cg(self) -> None:
        """Reset C_g to the Q-V fit for the current tau_A."""
        if self.w is not None:
            self._set_withstand(self._withstand(self.w.tau, None), None)

    def _set_shot(self, amplitude: float, tau_b: float) -> None:
        """Process the current shot with new values and show it."""
        if self.w is None or not self.shot_box.get():
            return
        s = self.shots[self.shot_box.get()]
        if amplitude <= 0:
            raise ValueError("The amplitude must stay positive")
        result = self._process(s, amplitude, tau_b)
        s.amplitude, s.tau, s.result = amplitude, tau_b, result
        self._fill_shot_list()
        self._draw_b(keep_view=True)

    def _current(self) -> _Shot | None:
        """The shot chosen on the Phase B tab (None before Run)."""
        return self.shots.get(self.shot_box.get())

    def _step_tau_b(self, d: float) -> None:
        """Arrow button: move tau_B of the current shot by d (us)."""
        if (s := self._current()) is not None:  # `:=` assigns and tests in one expression
            self._set_shot(s.amplitude, s.tau + d)

    def _set_tau_b(self, tau_b: float) -> None:
        """Typed value: set tau_B (us) of the current shot."""
        if (s := self._current()) is not None:
            self._set_shot(s.amplitude, tau_b)

    def _reset_tau_b(self) -> None:
        """Reset tau_B of the current shot to the automatic value."""
        if (s := self._current()) is not None:
            self._set_shot(s.amplitude, s.tau_auto)

    def _step_amplitude(self, d: float) -> None:
        """Arrow button: change the amplitude of the current shot by d (kV)."""
        if (s := self._current()) is not None:
            self._set_shot(s.amplitude + d, s.tau)

    def _set_amplitude(self, amplitude: float) -> None:
        """Typed value: set the amplitude (kV) of the current shot."""
        if (s := self._current()) is not None:
            self._set_shot(amplitude, s.tau)

    def _reset_amplitude(self) -> None:
        """Reset the amplitude of the current shot to the automatic value."""
        if (s := self._current()) is not None:
            self._set_shot(s.amplitude_auto, s.tau)


def run(db: Path | None = None) -> None:
    """Open the GUI window (optionally with a database already open) and wait until it is closed."""
    root = tk.Tk()
    _center(root, 1100, 850)
    App(root, db)
    root.mainloop()
