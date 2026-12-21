# ArcCharCalc

Extracts breakdown characteristics of medium-voltage insulators from LeCroy oscilloscope
recordings of lightning impulse tests (voltage and current). It replaces a reference Excel
workflow and is checked against its numbers.

Status (2026-12-03): work in progress, part of a diploma thesis. Positive polarity only has been
tested. The event `arc_i` is not implemented yet.

What it computes, per breakdown shot:

- U(t), Up, T1 of the voltage; I(t) and Q(t) of the currents;
- the geometric capacitance C_g of the gap (from a withstand shot, Q = C_g·(U − U(0)), U(0) = voltage at t_sync = 0);
- capacitive current I_c = C_g·dU_ref/dt and charge Q_g = C_g·(U_ref − U_ref(0));
- discharge current I_exc = I − I_c, charge Q_exc = Q − Q_g, energy E_exc = ∫U·I_exc dt;
- events and the values of t, U, I_exc, Q_exc at each of them:
  `fj` (final jump), `Ip1`, `Ip2` (current peaks). Leader inception (`li`) is left out of this first
  draft and comes back later with the other events and the modelling (its code is kept, commented out).

Units everywhere: µs, kV, A, µC, nF (pF in the GUI for C_g), mJ.

## Install the Windows app (no Python needed)

To only use the program on Windows (64-bit), install it like any other app. You do not need git,
uv or Python, nor administrator rights.

1. Download **`ArcCharCalc-<version>-Setup.exe`**:
   [latest Setup](https://aristotleuniversity-my.sharepoint.com/:u:/g/personal/lykasilias_office365_auth_gr/IQB4E9_0mxhDSaOm5_zmUkaMAQs9S049xRAbet2FE6vHxKg?e=iJCN3A).
2. Run it. The Setup is not digitally signed, so Windows shows *"Windows protected your PC"*:
   press **More info → Run anyway**. If **Smart App Control** is on, Windows blocks the app with no
   such option; it can only be turned off in Windows Security → App & browser control.
3. The app is installed for your user only (`%LOCALAPPDATA%\Programs\ArcCharCalc`) and appears in
   the Start menu as **Arc Characteristics Calculator**.
4. In the window: `New database…` (choose where the database is saved, e.g. a `results` folder),
   then `Import campaign folder…` with the oscilloscope data, organised as in **section 2**.
   Then see **section 3** for the GUI.

The app holds no data. Databases and campaign folders stay where you put them, outside the app.

**Update:** download the newer Setup and run it over the installed one. Your databases and data
are not touched. **Uninstall:** Windows Settings → Apps → Arc Characteristics Calculator.

The version is shown in the window title and is stored with every saved analysis.

## 1. Download and run on your computer

Works on Windows, macOS and Linux. You need two tools: **git** (to download the code) and
**uv** (it installs the right Python and all the packages by itself). You do not need to install
Python yourself.

### 1.1 Install the tools (once)

**git**

- Windows: download and install from <https://git-scm.com/download/win> (default options are fine).
- macOS: run `git --version` in Terminal; if git is missing, macOS offers to install it.
- Linux: from the package manager, e.g. `sudo apt install git`.

Skip git if you download the code as a ZIP (see 1.2, option B).

**uv** (see <https://docs.astral.sh/uv/getting-started/installation/>)

- Windows, in PowerShell:

  ```
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  ```

- macOS / Linux, in a terminal:

  ```
  curl -LsSf https://astral.sh/uv/install.sh | sh
  ```

**Close the terminal and open a new one**, then check that both work:

```
git --version
uv --version
```

### 1.2 Get the code

Choose a parent folder for the work (e.g. `Documents/thesis`). The program keeps data and results
**outside** its own folder, so the suggested layout is:

```
thesis/
├── ArcCharCalc/      the code (this repository)
├── data/raw/         the oscilloscope campaigns (section 2)
└── results/          the database and exported files
```

**Option A, with git** (recommended: updates are one command). In a terminal, inside the parent folder:

```
git clone https://github.com/EliasLykas/ArcCharCalc.git
```

**Option B, without git.** On <https://github.com/EliasLykas/ArcCharCalc> press
`Code` → `Download ZIP`, unzip it into the parent folder and rename the folder from
`ArcCharCalc-main` to `ArcCharCalc`.

Then create the two other folders next to it (the program does not create `data/`; `results/`
is where you will keep the database):

```
mkdir data
mkdir results
```

### 1.3 Install the program

Go into the code folder and let uv set everything up:

```
cd ArcCharCalc
uv sync
```

The first time this downloads Python 3.12 (if your computer does not have it) and the packages
(numpy, scipy, matplotlib), and creates a private environment in `ArcCharCalc/.venv`. Nothing
is installed system-wide. It takes a minute or two.

### 1.4 Put the data in place

Copy each campaign folder into `data/raw/`, organised exactly as described in **section 2**.
Do not put data inside `ArcCharCalc/`.

### 1.5 Start the GUI

From the `ArcCharCalc` folder, every time:

```
uv run arccharcalc gui
```

The window opens. The first time, press `New database…`, save it as
`results/arccharcalc.sqlite`, then `Import campaign folder…` and choose a folder in `data/raw/`
(details in section 3). Next time open the same database directly:

```
uv run arccharcalc gui ../results/arccharcalc.sqlite
```

All commands must be run from inside the `ArcCharCalc` folder (`cd` into it first).

**Without a terminal (Windows).** `uv sync` also creates `ArcCharCalc\.venv\Scripts\arccharcalc-gui.exe`.
Double-click it (or make a desktop shortcut to it) and the window opens directly; choose the
database with `Open database…`. Keep in mind:

- It is only a launcher for the Python in `.venv`: it works only on this computer and only while
  the `ArcCharCalc` folder stays where it is. If you move the folder, run `uv sync` again.
- There is no terminal, so after an error you see only the message box, not the full traceback.
  To find out what went wrong, start the GUI with `uv run arccharcalc gui` instead.
- Smart App Control may block it (see 1.7).

### 1.6 Update to a newer version

```
git pull
uv sync
```

(With the ZIP: download it again and replace the `ArcCharCalc` folder. Your data and database
are outside it and stay untouched.)

### 1.7 If something goes wrong

| Message | Cause and fix |
| --- | --- |
| `uv` / `git` is not recognised | The terminal was opened before the install: open a new one. |
| `os error 4551` (Windows) | Smart App Control blocks the program in `.venv`. It is a Windows security setting, not an error in the code. |
| `No module named '_tkinter'` (Linux) | The Python in use has no Tk. Install it (`sudo apt install python3-tk`) or let uv use its own Python: `uv python install 3.12`, then `uv sync` again. |
| `Database file … not found` | Wrong path to the database, or the command was not run from the `ArcCharCalc` folder. |
| An error box in the GUI | The full traceback is printed in the terminal the GUI was started from. |

### 1.8 Build the Windows app (new version of the Setup)

Needs, once, Inno Setup: `winget install JRSoftware.InnoSetup`. Then, from the `ArcCharCalc` folder:

1. Raise `version` in `pyproject.toml` (e.g. `0.1.0` → `0.2.0`), then run `uv sync`.
2. Run `.\packaging\build.ps1`.

It writes, outside the repository, to `../results/app/`:

- `dist/ArcCharCalc/`: the app folder (PyInstaller); `ArcCharCalc.exe` runs without Python;
- `ArcCharCalc-<version>-Setup.exe`: the installer (Inno Setup) to share.

The files are in `packaging/`: `gui_entry.py` (start script), `make_icon.py` (draws the icon),
`installer.iss` (installer settings), `build.ps1` (all steps). The build is a snapshot of the
code: after a change in `src/`, build again. For daily work keep using `uv run arccharcalc gui`.

## 2. How the data must be organised

This is the part that matters most: the program finds shots **only from folder and file names**.
If a name does not follow the rules below, the shot is not found, or the import stops with an error
and nothing is imported.

### 2.1 One campaign = one folder

```
<campaign folder>/                         e.g. 2024-04-15_56-1-2sheds_LI-1.2-50_pos/
├── README.md                              metadata (ignored by the program)
├── 11kV (Withstand Voltage)/              withstand shots: name contains "Withstand"
│   ├── C2_11_00000.csv
│   ├── C3_11_00000.csv
│   └── C4_11_00000.csv
├── 15.5kV/                                breakdown shots
│   ├── C2_15.5_00001.csv
│   ├── C3_15.5_00001.csv
│   ├── C4_15.5_00001.csv
│   ├── C2_15.5_00003.csv
│   └── ...
├── 16.25kV/
└── 30kV/
```

Rules:

| What | Rule |
| --- | --- |
| Campaign folder | Its **name is the campaign name** in the database. It must be unique: two campaigns with the same folder name are treated as one. Suggested form: `YYYY-MM-DD_<insulator>_<waveform>_<pos\|neg>`. |
| Files directly in the campaign folder | Ignored (put the `README.md` here). |
| Subfolders | Only the **first level** is searched (no deeper folders). One subfolder per charging level is the convention, but the folder name itself is not used as the level. |
| Withstand shots | Go in a subfolder whose name contains **`Withstand`** (exact case). Every shot in it is a withstand shot; every shot in any other subfolder is a breakdown shot. A campaign needs at least one withstand shot. |
| File names | `C<channel>_<level>_<number>.csv`, e.g. `C3_15.5_00003.csv`. |
| `<level>` | The charging level in kV, **taken from the file name**, not the folder. Must be a plain number with `.` as decimal point (`15.5`, not `15,5` or `15.5kV`): the expected peak of a breakdown is scaled by `level / withstand level`. Use the same level text in all three channels. |
| `<number>` | The oscilloscope shot counter, **exactly 5 digits** (`00003`). Gaps are fine (shots without breakdown can be left out). |
| Channels | Each shot needs one file per channel chosen at import (section 2.2), with the same level and number. A shot is found through its voltage file (e.g. `C3`); a missing current file stops the import, and so does a voltage channel with no files at all. |
| Other files | Any other file in a subfolder (e.g. a channel not chosen, images, notes) is ignored, **except** a file whose name starts with the voltage channel (e.g. `C3_`) but does not match the pattern: that stops the import. |
| Same level in two subfolders | Avoid it: level + number must identify a shot within the campaign. |

### 2.2 What each channel must be

Which oscilloscope channel (`C1` … `C4`) measures what is chosen **once per campaign, at import**
(GUI: the three channel lists next to `Import campaign folder…`; terminal: section 4), and shown
next to the campaign in the GUI. It cannot be changed later: importing the same campaign again with
other channels is refused. The fine-range current is optional: choose `none` for a campaign with only
two channels (voltage and coarse current); the results are the same, only its plots and columns are missing.

| Quantity | Default channel | Required | Conversion |
| --- | --- | --- | --- |
| Voltage, from the voltage divider | `C3` | yes | U (kV) = V · 1559.93 / 1000 |
| Current, coarse range (used for charge, C_g and all events) | `C4` | yes | I (A) = V · 100 |
| Current, fine range (may clip; used only for the plots) | `C2` | no | I (A) = V · 100 |

The scale factors are fixed in the code (`processing.py`), not read from the files. If a new set-up
uses other ratios, the constants in `processing.py` must be changed first (`DIVIDER_RATIO`, `CURRENT_SCALE`).

### 2.3 File format

LeCroy WaveRunner CSV, as saved by the oscilloscope, unchanged:

```
LECROYWR44Xi,12676,Waveform
Segments,1,SegmentSize,50001
Segment,TrigTime,TimeSinceSegment1
#1,15-Apr-2024 20:41:44,0
Time,Ampl
-5.0000053e-006,-0.275185
...
```

- 4 header lines and the `Time,Ampl` line; then time in **seconds** and amplitude in **volts**.
- Line 2 gives the number of samples, line 4 the trigger time (stored in the database).
- Plain ASCII, comma separated, `.` as decimal point. Do not open and re-save the files in Excel.
- The three channels of a shot must share the same time axis. A difference of one sample in
  length is fine (the longer ones are cut).

### 2.4 What the recording must contain

- **Pre-trigger part.** The offset of every channel is the mean from the start of the record up to
  0.2 µs before the pulse starts, and the pulse start is detected from the voltage channel against the noise of
  the first 2 µs. So each record must start **at least ~2.5 µs before the pulse** with no signal
  in it (the existing data start at −5 µs).
- **Sampling.** Tested with Δt = 1 ns and a −5…+45 µs window. Windows inside the code are given
  in µs, so another Δt works, but the GUI steps for τ (1 ns, 10 ns) assume 1 ns.
- **Same generator.** The withstand reference is a double exponential computed from the Marx
  generator of the lab (`LAB_MARX` in `generator.py`). Another generator needs other values there.

### 2.5 Polarity

The polarity (`+1` or `-1`) belongs to the whole campaign and is given **once, at import**.
It cannot be changed later: importing the same campaign again with the other polarity is refused.
Keep positive and negative shots in separate campaign folders.

It is the sign of the waves **in the CSV files**, not of the impulse: if the oscilloscope already inverts
the channels, a negative campaign is recorded positive and is imported with `+1` (e.g.
`56-2-2sheds_LI-1.2-50_neg`). With the wrong sign the Run stops with "The wave is mostly of the other polarity".
The results are always positive, so the real polarity is only in the campaign name.

### 2.6 Raw data stay untouched

The import only reads the CSVs and copies them into the database (SQLite). After that the program
never reads the raw folder again. Importing the same folder again skips the shots already stored;
if the content of a stored shot has changed on disk, the import stops with an error, because raw
data should never change. Adding new shot files to the folder and importing again adds only them.

## 3. Using the GUI

Start it from the `ArcCharCalc` folder:

```
uv run arccharcalc gui
```

or with a database already open:

```
uv run arccharcalc gui ../results/arccharcalc.sqlite
```

or by double-clicking `.venv\Scripts\arccharcalc-gui.exe` (Windows, see 1.5).

Keep the database in `../results/`, outside the repository.
While a slow step runs (Import, Run, Save) the cursor is an hourglass and the window does not
respond. During Run and Save a small window at the centre of the main window shows a progress bar
and the step it is on (Run: withstand, each shot, drawing the plots; Save: each shot, writing to the
database); it closes by itself at the end. The main window opens at the centre of the screen. Errors appear in a message box; the full traceback is printed in the terminal.

### 3.1 Tab "Data": choose, run, save

1. **Database.** `Open database…` for an existing `.sqlite` file, or `New database…` to create one.
2. **Import** (once per campaign). Set the polarity (`+1` / `-1`) and the channel of the voltage,
   the coarse current and the fine current (`none` if not recorded; section 2.2), then
   `Import campaign folder…` and choose the **campaign folder** (the one that contains the level
   subfolders, not a level subfolder). A message shows how many shots were added or skipped.
3. **Campaign.** Choose it in the list. The withstand and breakdown shots fill in.
4. **Withstand shot.** Choose the shot used as reference (if the campaign has several).
5. **Breakdown shots.** All are selected; Ctrl/Shift-click to choose a subset, or use **All** /
   **None**. Run, Save and Export work on the selected shots. A `*` after a shot in this list means
   it was changed by hand (its τ_B or amplitude, or τ_A or C_g of the withstand) and not saved yet.
6. **Run.** Processes the withstand (Phase A) and each selected shot (Phase B and events) with the
   automatic values. A shot that fails (e.g. no current peak) is skipped and listed in a warning;
   the others are kept. The results are on the tab **Results** (§3.1.1).
7. **Save.** Stores the withstand and the selected shots of the last Run, with their current values (manual corrections
   included) and the automatic ones. The database keeps one analysis per shot: saving a shot again
   replaces what was saved before (no history; the code version is stored with it). Nothing is
   stored until you press it. Computed waveforms are not stored: they are computed again from the
   raw shot and the stored values.

8. **Export…** Exports what is **saved** in the database for the selected shots (not unsaved changes).
   A small window asks for the waveforms (`t_sync, u, i_coarse, i_fine, i_c, i_exc, q_coarse,
   q_fine, q_g, q_exc, e_exc`), whether to include the withstand (`t_sync, u, q_coarse`) and the
   format; then you choose the folder. Before writing, a warning lists selected shots that were never
   saved (left out) and shots with unsaved changes (their saved values are exported).
   - **.xlsx**: one file per shot, `<campaign>_<level>kV_<shot>[_withstand].xlsx`, one sheet
     `waveforms`: the chosen waveforms against t_sync, every sample (no events, no charts).
   - **.txt**: one file per shot and waveform, `<campaign>_<level>kV_<shot>[_withstand]_<name>.txt`,
     as an ATP-EMTP point source: one `(t,value)` per line, t in s, value in kV, A, µC or mJ,
     only t_sync ≥ 0, and a last point (t_last + 1 sample, 0) so the source ends at zero.

   Files with the same name are overwritten.

### 3.1.1 Tab "Results"

The line at the top shows the withstand of the last Run: Up, T1, τ_A, C_g. The table shows per
shot: Up, amplitude, τ_B, T1 and the times of fj, Ip1, Ip2, with the current values (manual
corrections included). A `*` next to a value means it differs from the automatic value; `-` means
the event or value was not found.

### 3.2 Tab "Phase A (withstand)": τ_A and C_g

The withstand shot is shifted in time by τ_A onto the double exponential of the generator
(t_sync = t − τ_A). Plots:

- `Withstand vs double exponential`: check that the fronts overlap.
- `Q-V (C_g)`: charge against voltage on the front, with the fitted line Q = C_g·(U − U(0)), U(0) = voltage at t_sync = 0.

Corrections (each row: `◀◀ ◀ ▶ ▶▶ Reset [value] Set`):

| Row | Small / large step | Typed value in |
| --- | --- | --- |
| `tau_A` | 1 ns / 10 ns | µs |
| `C_g` | 0.1 pF / 1 pF | pF |

Type a value and press Enter or `Set` (a comma works as decimal point). `Reset` goes back to the
automatic value. Changing τ_A also moves every τ_B by the same amount, so each breakdown stays
where it was against the reference. Changing τ_A or C_g recomputes all breakdown shots.

### 3.3 Tab "Phase B (breakdown)": τ_B and amplitude

Choose the `Shot` and the `Plot`. The breakdown is shifted by τ_B onto the withstand, scaled to
the amplitude. The amplitude is the measured peak, or `Up_withstand · level / level_withstand` if the
measured peak is more than 2 % below that (breakdown on the front).

Plots:

| Plot | Shows |
| --- | --- |
| `Voltage vs reference` | Breakdown voltage and the scaled withstand: check the fronts overlap. |
| `Events` | U, I_exc, Q_exc, E_exc with the times of fj, Ip1, Ip2. |
| `I_exc vs I_c` | Discharge current and the capacitive current subtracted from it. |
| `Q vs Q_g` | Measured charge (coarse current), capacitive charge, discharge charge. |
| `Currents coarse/fine` | The two current channels on the same axis (only the coarse one if there is no fine channel). |
| `Current and voltage` | I (coarse) and U on two y axes. |
| `I_exc and Q_exc` | Discharge current and discharge charge on two y axes. |
| `Current and charge (coarse)` | Total measured current and charge (coarse) on two y axes. |

On the plots with two y axes, zero is at the same height on both.

Corrections: `tau_B` (1 ns / 10 ns, µs) and `Amplitude` (0.1 kV / 1 kV, kV), as in Phase A.
Every change recomputes only this shot.

### 3.4 Tab "Events"

One row per quantity (t, U, I_exc, Q_exc) for each event (fj, Ip1, Ip2), one column per shot,
as in the reference Excel. It always shows the current values, manual corrections included.

### 3.5 Plot tools (Phase A, Phase B)

- The matplotlib toolbar under each plot: zoom, pan, `Home` for the full view.
- `Cursor`: a vertical line on all axes; the values of every curve at that time are shown next to
  the switch. Left click fixes the cursor, the next left click releases it.
- `Y scale`: a slider from ×0.1 to ×10 that stretches all y axes of the plot together, around
  y = 0 (around the middle if 0 is not in view). It works on top of the toolbar zoom.
  `1×` takes it back. `Home` restores the axes but does not move the slider back.
- What is kept: when you change a value, or choose another **shot** on the same plot, the zoom,
  the y scale and a fixed cursor stay, so shots can be compared at the same view. Choosing another
  **plot**, or a new Run, starts from the full view (×1, cursor free).

## 4. Command line

Everything the GUI does without manual corrections can also be done from the terminal:

```
uv run arccharcalc import <db> <campaign folder> <+1|-1> [<voltage>,<coarse current>[,<fine current>]]
uv run arccharcalc <db> <campaign> <level> <shot> <withstand level> <withstand shot>
uv run arccharcalc show <db> <campaign>
uv run arccharcalc export <db> <campaign> <output folder> [csv|xlsx|txt]
```

Example (`<campaign>` is the folder name, `<shot>` the number without leading zeros):

```
uv run arccharcalc import ../results/arccharcalc.sqlite ../data/raw/56-1-2sheds_LI-1.2-50_pos +1
uv run arccharcalc import ../results/two_channels.sqlite <campaign folder> +1 C3,C4
uv run arccharcalc ../results/arccharcalc.sqlite 56-1-2sheds_LI-1.2-50_pos 15.5 3 11 0
uv run arccharcalc show ../results/arccharcalc.sqlite 56-1-2sheds_LI-1.2-50_pos
uv run arccharcalc export ../results/arccharcalc.sqlite 56-1-2sheds_LI-1.2-50_pos ../results/csv
```

The processing command saves the shot and its withstand; values saved before (e.g. corrected in
the GUI) are kept, shots never saved get the automatic values. `show` prints and plots everything
saved for a campaign, and `export` writes its computed waveforms, one CSV per shot named
`<campaign>_w<withstand>_<level>kV_<shot>.csv`; `xlsx` and `txt` write all waveforms of every saved
shot and its withstand, as the GUI's Export… (§3.1, step 8). All warn about a shot saved
before the τ_A or C_g of its withstand changed: save it again.

A database made before 2026-12-03 (with runs) is refused: it has to be migrated to a new file.

## 5. Known limits

- Negative impulses recorded inverted (`+1`) run; files with negative waves (`-1`) were tested only with mirrored positive shots.
- Scale factors, generator parameters and detection thresholds are constants in the modules, not
  per-campaign settings.
- `arc_i` (start of the arc) is not computed.
- A database made before 2026-12-15 (columns `C2`, `C3`, `C4`) does not open ("old format"): create a new
  database and import the campaigns again. Corrections saved by hand in the old one are not carried over.
- On Windows, Smart App Control may block `uv run` with "os error 4551"; this is a Windows setting,
  not the program.
- Method details, decisions and open questions: `plan/PLAN.md`, `plan/DECISIONS.md`, `plan/LOG.md`.
