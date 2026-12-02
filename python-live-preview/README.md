# Python Live Preview — Tkinter & PyQt in VS Code

Real-time, **state-preserving** live previewing for Python desktop GUIs.
Save your `.py` file → the preview window updates in place. No stop/restart, typed input stays, window stays where it was, and a mistake never destroys the last good UI.

Implements the system described in *"Development of a Real-Time Python GUI Previewing Environment for Tkinter and PyQt Applications"* (Capili & Lanuza).

## Quick start (Windows 10+, Python 3.10+, VS Code)

```powershell
pip install watchfiles psutil          # engine deps (psutil/watchfiles are optional but recommended)
pip install PyQt6                      # and/or PyQt5; Tkinter ships with Python
```

1. Open this folder in VS Code and press **F5** (Run Extension). *(To build a `.vsix`: `npm install`, `npm run package`.)*
2. In the new window open `examples/level1_login_tk.py` (or any Tkinter/PyQt file).
3. Click the ▶ button in the editor title bar, or **Ctrl+Alt+L**, or *Python Live Preview: Start Live Preview for Current File*.
4. Edit and **save**. The preview updates; errors appear as an overlay in the preview *and* as a red squiggle in the editor.

No VS Code? Run the engine directly:
`cd examples && set PYTHONPATH=..\engine && python -m live_preview level1_login_tk.py`

## How it maps to the thesis

| Thesis component | Where |
|---|---|
| File watcher (`watchfiles`) | `engine/live_preview/watcher.py` (falls back to mtime polling) |
| AST syntax guard (`ast.parse`) | `guard.parse` |
| Neutralise `sys.exit` (`ast.NodeTransformer`) | `guard.ExitNeutralizer` — also `exit()`, `quit()`, `os._exit()`, `raise SystemExit`, aliases |
| Framework Auto-Detector | `detector.py` (Tkinter / PyQt5 / PyQt6 from imports) |
| Adapter Pattern | `adapters/base.py`, `tk_adapter.py`, `qt_adapter.py` |
| Lifecycle monkey-patching | Tk: `tk.Tk`, `tk.Toplevel`, `mainloop`. Qt: `QApplication(...)`, `exec()/exec_()`, `QDialog.exec`, `QWidget.show*` — active **only while the script is being built** |
| Persistent preview host | hidden `Tk` root / single `QApplication` that owns the real event loop |
| State Snapshot Manager | `snapshot.py` + adapters (`Entry`/`ttk.Entry`/`Combobox` and `QLineEdit`, incl. cursor position) |
| Atomic UI Swapper | `commit()` in each adapter: build off-screen → restore state → show new → remove old |
| Visual Error Overlay | Tk: red panel over the window · Qt: translucent panel (`rgba`) · shows line + traceback, last valid UI stays underneath |
| VS Code extension (TypeScript) | `src/extension.ts` → `out/extension.js` |
| Telemetry logger (`perf_counter`, `psutil`) | `metrics.py` (CSV + summary JSON) |
| Benchmark suite (Levels 1–3, Tk + PyQt6) | `examples/level{1,2,3}_*` |
| 30 automated save-and-reload cycles | `benchmark.py` / command *Run Benchmark* |

## Behaviour details worth knowing

* **Only user-typed text is carried over.** Each field's default is remembered; if you *edit a default in code* you see the new default, if you *typed* something it is kept. Fields are matched by name (`name=` / `setObjectName`) or else by class + position.
* **Window position is preserved** across reloads (size follows your code).
* **Errors never close the preview.** Syntax errors are caught before execution; runtime errors in the build *or* later inside button callbacks show the overlay. Fix and save → overlay disappears.
* **Edits to sibling modules** (`import helpers`) trigger a reload and are re-imported fresh.
* **Switching framework** in the file (e.g. Tk → PyQt6) transparently restarts the host process once.
* `sys.exit()`/`quit()` in your script are stripped for preview only; your file is never modified.

## Benchmarking (for Chapter 4 data)

*Command palette → Python Live Preview: Run Benchmark*, or:

```powershell
python -m live_preview examples\level2_settings_pyqt6.py --benchmark 30 --metrics results\l2_qt.csv
```

It copies the file to a temp dir, performs 30 real save→watch→reload cycles (typing a probe string into every field before each save, and injecting a syntax error every 10th cycle), and writes:

* `*.csv` — per cycle: `reload_latency_ms`, `save_to_render_ms`, `cpu_percent`, `rss_mb`, `peak_rss_mb`, `state_captured/restored/retention_pct`, `error_recovery_ok`
* `*.summary.json` — mean / median / p95 / min / max, retention %, error-recovery rate %

`reload_latency_ms` = watcher detection → painted window. `save_to_render_ms` = file mtime → painted window (includes OS/watch delay; closest to the thesis definition).

## Settings

`pythonLivePreview.pythonPath`, `.framework` (auto/tkinter/pyqt5/pyqt6), `.alwaysOnTop`, `.debounceMs`, `.forcePolling`, `.benchmarkCycles`.

## Tests

```
python -m unittest discover -s tests -p "test_*.py"     # display-free engine tests (19)
```

## Known limitations

* Tk overlay is opaque (Tk cannot alpha-blend a child widget); Qt overlay is translucent.
* State preservation covers text inputs (as scoped in the thesis). Checkboxes, combobox selection, table rows etc. reset on reload; extending is a small change in `_fields()` of each adapter.
* `QDialog.exec()` / modal dialogs created at module level are shown non-modally in the preview.
* On Windows a new window may take focus when it appears; `alwaysOnTop` keeps it visible beside the editor.
* Scripts that start threads/timers at import time will start them again on each reload.
* wxPython/Kivy are out of scope (per the delimitations) but would be one new `Adapter` subclass.
