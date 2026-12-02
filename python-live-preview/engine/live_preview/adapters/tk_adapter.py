"""Tkinter adapter.

Design
------
* A hidden, persistent ``tk.Tk`` *host* owns the real ``mainloop()``.
* While user code is being (re)built, ``tk.Tk`` / ``tk.Toplevel`` / ``mainloop``
  are monkey-patched: every ``tk.Tk()`` the script creates becomes a withdrawn
  ``Toplevel`` of the host, and ``mainloop()`` becomes a no-op.
* The new window tree is built *off-screen*. Only if the whole script ran
  without error is it shown (atomic UI swap); the old windows are then removed.
  On any error the partial build is discarded and the last valid UI stays.
"""
from __future__ import annotations

import contextlib
import re
import tkinter as tk
import traceback
from tkinter import ttk
from typing import Callable, List, Optional, Tuple

from ..errors import ErrorInfo, PreviewError, from_exception
from ..snapshot import FieldState, RestoreStats, SnapshotManager, assign_keys
from .base import Adapter

_GEOM_POS = re.compile(r"^\d+x\d+([+-]-?\d+)([+-]-?\d+)$")


class TkAdapter(Adapter):
    key = "tkinter"

    def __init__(self, topmost: bool = False) -> None:
        super().__init__(topmost)
        self.RealTk = tk.Tk
        self.RealToplevel = tk.Toplevel
        self.root: Optional[tk.Tk] = None
        self.windows: List[tk.Misc] = []
        self._captured: Optional[List[tk.Misc]] = None
        self._overlays: dict = {}
        self._placeholder: Optional[tk.Misc] = None
        self._last_pos: Optional[Tuple[str, str]] = None
        self._stopping = False
        self.snaps = SnapshotManager()
        self._make_patch_classes()

    # ------------------------------------------------------------------ host
    def start(self, engine) -> int:
        self.engine = engine
        root = self.RealTk()
        root.withdraw()
        root.title("Python Live Preview Host")
        root.report_callback_exception = self._on_callback_exception
        root.protocol("WM_DELETE_WINDOW", self.stop)
        self.root = root
        root.after(10, self._poll)
        root.mainloop()
        return 0

    def stop(self) -> None:
        self._stopping = True
        if self.root is not None:
            try:
                self.root.quit()
            except tk.TclError:
                pass

    def schedule(self, ms: int, fn: Callable[[], None]) -> None:
        self.root.after(ms, fn)

    def _poll(self) -> None:
        try:
            self._prune_and_track()
            self.engine.process_pending()
        except Exception:
            traceback.print_exc()
        finally:
            if not self._stopping and self.root is not None:
                self.root.after(25, self._poll)

    def _on_callback_exception(self, exc, val, tb) -> None:
        self.engine.handle_runtime_error(from_exception(val, self.engine.path, tb))

    # ------------------------------------------------- lifecycle patching
    def _make_patch_classes(self) -> None:
        adapter = self
        RT = self.RealToplevel

        class PreviewTk(RT):  # type: ignore[misc, valid-type]
            """Stands in for tk.Tk: a withdrawn Toplevel docked on the host."""

            def __init__(self, screenName=None, baseName=None, className="Tk",
                         useTk=True, sync=False, use=None):
                RT.__init__(self, adapter.root)
                self._lp_after: set = set()
                self.withdraw()
                adapter._register(self)

            def mainloop(self, n=0):
                return None

            def quit(self):
                return None

            def after(self, ms, func=None, *args):
                ident = RT.after(self, ms, func, *args)
                if ident:
                    self._lp_after.add(ident)
                return ident

            def after_cancel(self, ident):
                self._lp_after.discard(ident)
                return RT.after_cancel(self, ident)

            def destroy(self):
                for ident in list(getattr(self, "_lp_after", ())):
                    try:
                        RT.after_cancel(self, ident)
                    except Exception:
                        pass
                self._lp_after = set()
                RT.destroy(self)

        PreviewTk.__name__ = PreviewTk.__qualname__ = "Tk"

        class PreviewToplevel(RT):  # type: ignore[misc, valid-type]
            """Root-level Toplevels created during a build are held back too."""

            def __init__(self, master=None, *args, **kw):
                root_level = master is None or master is adapter.root
                RT.__init__(self, adapter.root if master is None else master, *args, **kw)
                if root_level and adapter._captured is not None:
                    self.withdraw()
                    adapter._register(self)

        PreviewToplevel.__name__ = PreviewToplevel.__qualname__ = "Toplevel"
        self.PreviewTk = PreviewTk
        self.PreviewToplevel = PreviewToplevel

    def _register(self, win) -> None:
        if self._captured is not None:
            self._captured.append(win)

    @contextlib.contextmanager
    def patched(self):
        saved = [(tk, "Tk", tk.Tk), (tk, "Toplevel", tk.Toplevel),
                 (tk.Misc, "mainloop", tk.Misc.mainloop), (tk, "mainloop", tk.mainloop)]
        tk.Tk = self.PreviewTk
        tk.Toplevel = self.PreviewToplevel
        tk.Misc.mainloop = lambda self, n=0: None
        tk.mainloop = lambda n=0: None
        try:
            yield
        finally:
            for obj, name, value in saved:
                setattr(obj, name, value)

    # ----------------------------------------------------------- utilities
    @staticmethod
    def _alive(w) -> bool:
        try:
            return bool(w.winfo_exists())
        except tk.TclError:
            return False
        except Exception:
            return False

    def _walk(self, widget):
        for child in widget.winfo_children():
            if getattr(child, "_lp_overlay", False):
                continue
            yield child
            yield from self._walk(child)

    def _fields(self, windows) -> List[Tuple[str, tk.Misc]]:
        items = []
        for wi, win in enumerate(windows):
            if not self._alive(win):
                continue
            for w in self._walk(win):
                if isinstance(w, tk.Entry):          # tk.Entry, ttk.Entry, ttk.Combobox
                    name = getattr(w, "_name", "") or ""
                    explicit = name and not (name.startswith("!") or name.isdigit())
                    items.append((wi, w.winfo_class(), name if explicit else None, w))
        return assign_keys(items)

    @staticmethod
    def _read(w) -> FieldState:
        try:
            cur = int(w.index("insert"))
        except Exception:
            cur = None
        return FieldState("", str(w.get()), cur)

    @staticmethod
    def _write(w, value: str, cursor: Optional[int]) -> None:
        if isinstance(w, ttk.Entry):
            flags = w.state()
            w.state(["!disabled", "!readonly"])
            try:
                w.delete(0, "end")
                w.insert(0, value)
                if cursor is not None:
                    w.icursor(cursor)
            finally:
                for f in ("disabled", "readonly"):
                    if f in flags:
                        w.state([f])
        else:
            state = str(w.cget("state"))
            if state != "normal":
                w.configure(state="normal")
            try:
                w.delete(0, "end")
                w.insert(0, value)
                if cursor is not None:
                    w.icursor(cursor)
            finally:
                if state != "normal":
                    w.configure(state=state)

    @staticmethod
    def _position(w) -> Optional[Tuple[str, str]]:
        try:
            m = _GEOM_POS.match(w.geometry())
            return (m.group(1), m.group(2)) if m else None
        except tk.TclError:
            return None

    def _prune_and_track(self) -> None:
        self.windows = [w for w in self.windows if self._alive(w)]
        if self.windows and self.windows[0].state() != "withdrawn":
            pos = self._position(self.windows[0])
            if pos:
                self._last_pos = pos

    # --------------------------------------------------------- build cycle
    def begin_build(self) -> None:
        self._captured = []

    def capture_state(self) -> dict:
        states = []
        for key, w in self._fields(self.windows):
            fs = self._read(w)
            fs.key = key
            states.append(fs)
        return self.snaps.capture(states)

    def commit(self, state: dict) -> RestoreStats:
        captured, self._captured = self._captured or [], None
        new = [w for w in captured if self._alive(w)]
        if not new:
            raise PreviewError(ErrorInfo(
                "config",
                "The script finished without creating a Tk() window. "
                "Create your window at module level or under `if __name__ == '__main__':`.",
                file=self.engine.path))
        old = list(self.windows)
        pos = self._position(old[0]) if old and self._alive(old[0]) else self._last_pos
        for w in new:
            w.update_idletasks()

        # -- State Snapshot Manager: baseline first, then restore typed input
        pairs = self._fields(new)
        baseline = []
        for key, w in pairs:
            fs = self._read(w)
            fs.key = key
            baseline.append(fs)
        self.snaps.set_baselines(baseline)
        by_key = dict(pairs)
        stats = RestoreStats(captured=len(state))
        for key, fs in state.items():
            w = by_key.get(key)
            if w is None:
                continue
            try:
                self._write(w, fs.value, fs.cursor)
                if str(w.get()) == fs.value:
                    stats.restored += 1
            except tk.TclError:
                pass

        # -- Atomic UI swap
        if pos:
            try:
                new[0].geometry(f"{pos[0]}{pos[1]}")
            except tk.TclError:
                pass
        for w in new:
            if self.topmost:
                try:
                    w.attributes("-topmost", True)
                except tk.TclError:
                    pass
            w.deiconify()
        self.windows = new
        self._overlays.clear()
        for w in old:
            try:
                w.destroy()
            except tk.TclError:
                pass
        if self._placeholder is not None and self._alive(self._placeholder):
            self._placeholder.destroy()
        self._placeholder = None
        self.root.update()                       # force paint => "visual update"
        self._prune_and_track()
        return stats

    def abort_build(self) -> None:
        captured, self._captured = self._captured or [], None
        for w in captured:
            try:
                w.destroy()
            except Exception:
                pass

    # ------------------------------------------------------------- overlay
    def _ensure_placeholder(self):
        if self._placeholder is not None and self._alive(self._placeholder):
            return self._placeholder
        ph = self.RealToplevel(self.root)
        ph.title("Python Live Preview")
        ph.geometry("520x300")
        if self._last_pos:
            try:
                ph.geometry(f"{self._last_pos[0]}{self._last_pos[1]}")
            except tk.TclError:
                pass
        self._placeholder = ph
        return ph

    def show_error(self, info: ErrorInfo) -> None:
        targets = [w for w in self.windows if self._alive(w)] or [self._ensure_placeholder()]
        for win in targets:
            old = self._overlays.pop(win, None)
            if old is not None:
                try:
                    old.destroy()
                except tk.TclError:
                    pass
            frame = tk.Frame(win, bg="#7a1414", highlightthickness=0)
            frame._lp_overlay = True
            tk.Label(frame, text=info.title, bg="#7a1414", fg="#ffffff", anchor="w",
                     font=("Segoe UI", 10, "bold")).pack(fill="x", padx=8, pady=(6, 2))
            body = tk.Text(frame, height=6, bg="#5c0f0f", fg="#ffecec", relief="flat",
                           borderwidth=0, wrap="word", font=("Consolas", 9))
            body.insert("1.0", info.body)
            body.configure(state="disabled")
            body.pack(fill="both", expand=True, padx=8, pady=(0, 8))
            frame.place(relx=0.0, rely=1.0, relwidth=1.0, height=170, anchor="sw")
            frame.lift()
            self._overlays[win] = frame

    # ---------------------------------------------------------- telemetry
    def window_ids(self) -> Tuple[int, ...]:
        return tuple(id(w) for w in self.windows if self._alive(w))

    def fill_probe(self, tag: str) -> int:
        n = 0
        for _key, w in self._fields(self.windows):
            try:
                self._write(w, f"{tag}-{n}", None)
                n += 1
            except tk.TclError:
                pass
        return n
