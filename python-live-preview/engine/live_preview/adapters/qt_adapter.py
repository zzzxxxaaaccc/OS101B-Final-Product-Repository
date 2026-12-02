"""PyQt5 / PyQt6 adapter.

Design
------
* One persistent ``QApplication`` (the *host*) owns the real event loop.
* While user code is built: ``QApplication(...)`` returns the host instance,
  ``QApplication.exec()/exec_()`` and ``QDialog.exec()`` become no-ops, and
  ``QWidget.show()`` (and friends) *defer* top-level windows instead of showing
  them.  The new window tree therefore exists fully in memory, hidden.
* On success the deferred windows are shown and the old ones are hidden and
  scheduled for deletion (atomic UI swap).  On error the partial build is
  dropped and the last valid window stays, with an error overlay on top.
"""
from __future__ import annotations

import contextlib
import importlib
import sys
import traceback
from typing import Callable, List, Optional, Tuple

from ..errors import ErrorInfo, PreviewError, from_exception
from ..snapshot import FieldState, RestoreStats, SnapshotManager, assign_keys
from .base import Adapter

_MISSING = object()
_SHOW_NAMES = ("show", "showMaximized", "showMinimized", "showFullScreen", "showNormal")


def _enum(cls, scope: str, name: str):
    """PyQt5 and PyQt6 both accept ``Class.Scope.Name``; fall back to ``Class.Name``."""
    holder = getattr(cls, scope, None)
    if holder is not None and hasattr(holder, name):
        return getattr(holder, name)
    return getattr(cls, name)


class QtAdapter(Adapter):
    def __init__(self, binding: str, topmost: bool = False) -> None:
        super().__init__(topmost)
        self.binding = binding
        self.key = binding.lower()
        self.QtCore = importlib.import_module(f"{binding}.QtCore")
        self.QtGui = importlib.import_module(f"{binding}.QtGui")
        self.QtWidgets = importlib.import_module(f"{binding}.QtWidgets")
        self.Qt = self.QtCore.Qt
        W = self.QtWidgets
        self.RealApp = W.QApplication
        self._orig_show = {n: getattr(W.QWidget, n) for n in _SHOW_NAMES}
        self.app = None
        self.windows: list = []
        self._captured: Optional[List[Tuple[object, str]]] = None
        self._overlays: dict = {}
        self._placeholder = None
        self._last_pos = None
        self.snaps = SnapshotManager()
        self._real_exec = None
        self._make_proxy()
        self.Overlay = self._make_overlay_class()

    # ------------------------------------------------------------------ host
    def start(self, engine) -> int:
        self.engine = engine
        W, C = self.QtWidgets, self.QtCore
        self.app = W.QApplication.instance() or W.QApplication(sys.argv[:1] or ["live_preview"])
        self.app.setQuitOnLastWindowClosed(False)
        self._real_exec = getattr(self.app, "exec_", None) or getattr(self.app, "exec")
        sys.excepthook = self._excepthook
        self._timer = C.QTimer(self.app)
        self._timer.setInterval(25)
        self._timer.timeout.connect(self._poll)
        self._timer.start()
        return int(self._real_exec() or 0)

    def stop(self) -> None:
        if self.app is not None:
            self.app.quit()

    def schedule(self, ms: int, fn: Callable[[], None]) -> None:
        self.QtCore.QTimer.singleShot(ms, fn)

    def _poll(self) -> None:
        try:
            self._prune_and_track()
            self.engine.process_pending()
        except Exception:
            traceback.print_exc()

    def _excepthook(self, etype, exc, tb) -> None:
        if issubclass(etype, KeyboardInterrupt):
            sys.__excepthook__(etype, exc, tb)
            return
        self.engine.handle_runtime_error(from_exception(exc, self.engine.path, tb))

    # ------------------------------------------------- lifecycle patching
    def _make_proxy(self) -> None:
        adapter = self

        class QApplicationProxy(self.RealApp):  # type: ignore[misc, valid-type]
            def __new__(cls, *args, **kwargs):
                return adapter.app

        QApplicationProxy.__name__ = QApplicationProxy.__qualname__ = "QApplication"
        self.Proxy = QApplicationProxy

    def _capture(self, widget, mode: str) -> None:
        if self._captured is None:
            return
        for i, (w, _m) in enumerate(self._captured):
            if w is widget:
                self._captured[i] = (widget, mode)
                return
        self._captured.append((widget, mode))

    @contextlib.contextmanager
    def patched(self):
        W = self.QtWidgets
        undo: list = []
        adapter = self

        def setp(owner, name, value):
            raw = owner.__dict__.get(name, _MISSING)
            setattr(owner, name, value)
            undo.append((owner, name, raw))

        # 1) QApplication(...) -> the persistent host instance
        setp(W, "QApplication", self.Proxy)

        # 2) blocking event loops become no-ops
        noexec = staticmethod(lambda *a, **k: 0)
        for n in ("exec", "exec_"):
            if hasattr(self.RealApp, n):
                setp(self.RealApp, n, noexec)

        def dialog_exec(widget, *a, **k):
            adapter._capture(widget, "show")
            return 0

        for n in ("exec", "exec_"):
            if hasattr(W.QDialog, n):
                setp(W.QDialog, n, dialog_exec)

        # 3) top-level show() calls are deferred until the build succeeds
        def make_show(name):
            orig = self._orig_show[name]

            def patched_show(widget, *a, **k):
                if widget.isWindow():
                    adapter._capture(widget, name)
                else:
                    orig(widget, *a, **k)
            return patched_show

        for n in _SHOW_NAMES:
            setp(W.QWidget, n, make_show(n))

        orig_set_visible = W.QWidget.setVisible

        def patched_set_visible(widget, visible):
            if visible and widget.isWindow():
                adapter._capture(widget, "show")
            else:
                orig_set_visible(widget, visible)

        setp(W.QWidget, "setVisible", patched_set_visible)
        try:
            yield
        finally:
            for owner, name, raw in reversed(undo):
                if raw is _MISSING:
                    try:
                        delattr(owner, name)
                    except AttributeError:
                        pass
                else:
                    setattr(owner, name, raw)

    # ----------------------------------------------------------- utilities
    @staticmethod
    def _alive(w) -> bool:
        try:
            w.objectName()
            return True
        except RuntimeError:          # wrapped C++ object already deleted
            return False

    def _fields(self, windows) -> List[Tuple[str, object]]:
        W = self.QtWidgets
        items = []
        for wi, win in enumerate(windows):
            if not self._alive(win):
                continue
            for le in win.findChildren(W.QLineEdit):
                name = le.objectName()
                if name.startswith("qt_"):
                    continue
                if isinstance(le.parent(), (W.QAbstractSpinBox, W.QComboBox)):
                    continue
                items.append((wi, type(le).__name__, name or None, le))
        return assign_keys(items)

    def _prune_and_track(self) -> None:
        self.windows = [w for w in self.windows if self._alive(w)]
        if self.windows and self.windows[0].isVisible():
            self._last_pos = self.QtCore.QPoint(self.windows[0].frameGeometry().topLeft())

    # --------------------------------------------------------- build cycle
    def begin_build(self) -> None:
        self._captured = []

    def capture_state(self) -> dict:
        states = [FieldState(k, le.text(), le.cursorPosition()) for k, le in self._fields(self.windows)]
        return self.snaps.capture(states)

    def commit(self, state: dict) -> RestoreStats:
        captured, self._captured = self._captured or [], None
        new = [(w, m) for (w, m) in captured if self._alive(w)]
        if not new:
            raise PreviewError(ErrorInfo(
                "config",
                "No top-level window was shown. Call window.show() (or showMaximized()) "
                "at module level or under `if __name__ == '__main__':`.",
                file=self.engine.path))
        old = [w for w in self.windows if self._alive(w)]
        pos = None
        if old:
            pos = self.QtCore.QPoint(old[0].frameGeometry().topLeft())
        elif self._last_pos is not None:
            pos = self._last_pos

        # -- State Snapshot Manager: baseline first, then restore typed input
        pairs = self._fields([w for w, _ in new])
        self.snaps.set_baselines([FieldState(k, le.text()) for k, le in pairs])
        by_key = dict(pairs)
        stats = RestoreStats(captured=len(state))
        for key, fs in state.items():
            le = by_key.get(key)
            if le is None:
                continue
            le.setText(fs.value)
            if fs.cursor is not None:
                le.setCursorPosition(fs.cursor)
            if le.text() == fs.value:
                stats.restored += 1

        # -- Atomic UI swap
        flag = _enum(self.Qt, "WindowType", "WindowStaysOnTopHint")
        for i, (w, mode) in enumerate(new):
            if i == 0 and pos is not None:
                w.move(pos)
            if self.topmost:
                w.setWindowFlag(flag, True)
            self._orig_show[mode](w)
        self.windows = [w for w, _ in new]
        self._overlays.clear()
        for w in old:
            w.hide()
            w.deleteLater()
        if self._placeholder is not None and self._alive(self._placeholder):
            self._placeholder.hide()
            self._placeholder.deleteLater()
        self._placeholder = None
        self.app.processEvents()                  # paint => "visual update"
        self._prune_and_track()
        return stats

    def abort_build(self) -> None:
        captured, self._captured = self._captured or [], None
        for w, _m in captured:
            if self._alive(w):
                w.hide()
                w.deleteLater()

    # ------------------------------------------------------------- overlay
    def _make_overlay_class(self):
        W, C = self.QtWidgets, self.QtCore
        Qt = self.Qt
        resize_type = _enum(C.QEvent, "Type", "Resize")
        styled_bg = _enum(Qt, "WidgetAttribute", "WA_StyledBackground")

        class ErrorOverlay(W.QFrame):
            """Translucent, non-destructive diagnostic panel docked over a window."""

            def __init__(self, parent, info: ErrorInfo):
                super().__init__(parent)
                self.setObjectName("lp_error_overlay")
                self.setAttribute(styled_bg, True)
                self.setStyleSheet(
                    "#lp_error_overlay{background-color:rgba(122,20,20,225);}"
                    "QLabel{color:#fff;font-weight:bold;}"
                    "QPlainTextEdit{background:transparent;color:#ffecec;border:none;"
                    "font-family:Consolas,'Courier New',monospace;font-size:9pt;}")
                lay = W.QVBoxLayout(self)
                lay.setContentsMargins(10, 8, 10, 8)
                lay.setSpacing(4)
                self._title = W.QLabel()
                self._body = W.QPlainTextEdit()
                self._body.setReadOnly(True)
                lay.addWidget(self._title)
                lay.addWidget(self._body)
                parent.installEventFilter(self)
                self.set_info(info)
                self.reposition()
                self.show()

            def set_info(self, info: ErrorInfo) -> None:
                self._title.setText(info.title)
                self._body.setPlainText(info.body)

            def reposition(self) -> None:
                p = self.parentWidget()
                h = min(p.height(), max(160, int(p.height() * 0.45)))
                self.setGeometry(0, p.height() - h, p.width(), h)
                self.raise_()

            def eventFilter(self, obj, ev):
                if obj is self.parentWidget() and ev.type() == resize_type:
                    self.reposition()
                return False

        return ErrorOverlay

    def show_error(self, info: ErrorInfo) -> None:
        targets = [w for w in self.windows if self._alive(w)]
        if not targets:
            if self._placeholder is None or not self._alive(self._placeholder):
                ph = self.QtWidgets.QWidget()
                ph.setWindowTitle("Python Live Preview")
                ph.resize(520, 300)
                if self._last_pos is not None:
                    ph.move(self._last_pos)
                self._orig_show["show"](ph)
                self._placeholder = ph
            targets = [self._placeholder]
        for win in targets:
            ov = self._overlays.get(id(win))
            if ov is not None and self._alive(ov):
                ov.set_info(info)
                ov.reposition()
                ov.show()
            else:
                self._overlays[id(win)] = self.Overlay(win, info)

    # ---------------------------------------------------------- telemetry
    def window_ids(self) -> Tuple[int, ...]:
        return tuple(id(w) for w in self.windows if self._alive(w))

    def fill_probe(self, tag: str) -> int:
        n = 0
        for _k, le in self._fields(self.windows):
            le.setText(f"{tag}-{n}")
            n += 1
        return n
