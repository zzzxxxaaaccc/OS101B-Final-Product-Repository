"""Preview engine: ties watcher -> AST guard -> detector -> adapter together."""
from __future__ import annotations

import builtins
import datetime as _dt
import hashlib
import importlib
import importlib.util
import json
import os
import queue
import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable, List, Optional

from . import detector, guard
from .adapters import create_adapter
from .errors import ErrorInfo, PreviewError, from_exception
from .metrics import MetricsLogger, ResourceProbe
from .watcher import FileWatcher

PROTO_PREFIX = "@@LP@@ "
RESTART_EXIT_CODE = 75
_ENGINE_DIR = os.path.dirname(os.path.abspath(__file__))
_SKIP_PURGE = ("site-packages", "dist-packages", "__pycache__", os.sep + ".venv" + os.sep,
               os.sep + "venv" + os.sep, os.sep + "env" + os.sep)


@dataclass
class ReloadRequest:
    reason: str
    t_detect: float
    t_enqueue: float
    force: bool = False


class Engine:
    def __init__(self, target: str, *, framework: str = "auto",
                 metrics_path: Optional[str] = None, watch: bool = True,
                 force_poll: bool = False, topmost: bool = False,
                 managed: bool = False, debounce_ms: int = 40) -> None:
        self.path = os.path.abspath(target)
        self.dir = os.path.dirname(self.path)
        self.framework_opt = framework
        self.watch = watch
        self.force_poll = force_poll
        self.topmost = topmost
        self.managed = managed
        self.debounce = debounce_ms / 1000.0
        self.adapter = None
        self.watcher: Optional[FileWatcher] = None
        self.metrics = MetricsLogger(metrics_path)
        self.probe = ResourceProbe()
        self.benchmark = None                       # set by benchmark.Benchmark
        self.record_listeners: List[Callable[[dict], None]] = []
        self.cycle = 0
        self._queue: "queue.Queue[ReloadRequest]" = queue.Queue()
        self._pending: List[ReloadRequest] = []
        self._last_digest: Optional[str] = None
        self._emit_lock = threading.Lock()
        self._stop_flag = False
        self._exit_code: Optional[int] = None

    # ------------------------------------------------------------ protocol
    def emit(self, event: dict) -> None:
        line = PROTO_PREFIX + json.dumps(event, ensure_ascii=False)
        with self._emit_lock:
            out = sys.__stdout__
            try:
                out.write(line + "\n")
                out.flush()
            except Exception:
                pass

    # ----------------------------------------------------------- lifecycle
    def _read_source(self) -> str:
        with open(self.path, "r", encoding="utf-8-sig") as fh:
            return fh.read()

    def _choose_framework(self) -> str:
        if self.framework_opt != "auto":
            return self.framework_opt
        try:
            src = self._read_source()
        except OSError:
            return detector.TKINTER
        try:
            det = detector.detect(guard.parse(src, self.path))
            if det.framework:
                return det.framework
        except PreviewError:
            pass
        return detector.detect_from_text(src) or detector.TKINTER

    def run(self) -> int:
        sys.dont_write_bytecode = True
        if not os.path.isfile(self.path):
            self.emit({"event": "fatal", "message": f"File not found: {self.path}"})
            return 2
        fw = self._choose_framework()
        try:
            self.adapter = create_adapter(fw, topmost=self.topmost)
        except ImportError as exc:
            hint = {"pyqt5": "pip install PyQt5", "pyqt6": "pip install PyQt6",
                    "tkinter": "install Python with Tcl/Tk support"}.get(fw, "")
            self.emit({"event": "fatal", "message": f"Cannot load {fw}: {exc}. {hint}"})
            return 2
        if self.watch:
            self.watcher = FileWatcher(self.dir, self._on_file_event,
                                       force_poll=self.force_poll,
                                       debounce_ms=int(self.debounce * 1000))
            self.watcher.start()
        if self.managed:
            threading.Thread(target=self._stdin_loop, daemon=True, name="lp-stdin").start()
        self.emit({"event": "ready", "framework": fw, "file": self.path, "pid": os.getpid(),
                   "watcher": self.watcher.backend if self.watcher else "off"})
        self.request_reload("initial", force=True)
        try:
            code = self.adapter.start(self)
        finally:
            if self.watcher:
                self.watcher.stop()
        return self._exit_code if self._exit_code is not None else code

    def request_stop(self) -> None:
        self._queue.put(ReloadRequest("stop", time.perf_counter(), time.perf_counter()))

    def _stdin_loop(self) -> None:
        for raw in sys.stdin:
            cmd = raw.strip().lower()
            if cmd == "reload":
                self.request_reload("command")
            elif cmd == "force":
                self.request_reload("command-force", force=True)
            elif cmd == "stop":
                self.request_stop()
                return
        self.request_stop()                           # parent closed the pipe

    # ---------------------------------------------------------- scheduling
    def _on_file_event(self, path: str, t_detect: float) -> None:
        is_target = os.path.normcase(os.path.abspath(path)) == os.path.normcase(self.path)
        self.request_reload("watcher" if is_target else "dependency", force=not is_target, t_detect=t_detect)

    def request_reload(self, reason: str, force: bool = False, t_detect: Optional[float] = None) -> None:
        now = time.perf_counter()
        self._queue.put(ReloadRequest(reason, t_detect or now, now, force))

    def process_pending(self) -> None:
        """Called from the GUI thread by the adapter's poll timer."""
        try:
            while True:
                self._pending.append(self._queue.get_nowait())
        except queue.Empty:
            pass
        if not self._pending:
            return
        if any(r.reason == "stop" for r in self._pending):
            self._pending.clear()
            self.adapter.stop()
            return
        if time.perf_counter() - self._pending[-1].t_enqueue < self.debounce:
            return                                       # let editors finish writing
        batch, self._pending = self._pending, []
        first = min(batch, key=lambda r: r.t_detect)
        self.reload(first.reason, first.t_detect, any(r.force for r in batch))

    # ------------------------------------------------------------- reload
    def _enter_script_env(self) -> None:
        os.chdir(self.dir)
        sys.argv = [self.path]
        if self.dir in sys.path:
            sys.path.remove(self.dir)
        sys.path.insert(0, self.dir)

    def _purge_local_modules(self) -> None:
        """Forget sibling modules so edits to imported project files take effect."""
        root = os.path.normcase(self.dir) + os.sep
        for name, mod in list(sys.modules.items()):
            f = getattr(mod, "__file__", None)
            if not f:
                continue
            nf = os.path.normcase(os.path.abspath(f))
            if (nf.startswith(root) and not nf.startswith(_ENGINE_DIR)
                    and not any(s in nf for s in _SKIP_PURGE) and nf != os.path.normcase(self.path)):
                sys.modules.pop(name, None)
                # .pyc validity is mtime(1s)+size based: two quick saves of equal size
                # would otherwise import stale bytecode.
                try:
                    pyc = importlib.util.cache_from_source(f)
                    if os.path.exists(pyc):
                        os.remove(pyc)
                except (OSError, NotImplementedError, ValueError):
                    pass
        importlib.invalidate_caches()

    def reload(self, reason: str, t_detect: float, force: bool) -> None:
        ad = self.adapter
        token = self.probe.start()
        try:
            mtime = os.stat(self.path).st_mtime
            source = self._read_source()
        except OSError as exc:
            self._finish("config_error", reason, t_detect, token, None, 0, None,
                         ErrorInfo("config", f"Cannot read file: {exc}", file=self.path))
            return
        digest = hashlib.sha1(source.encode("utf-8", "replace")).hexdigest()
        if not force and digest == self._last_digest:
            return
        self._last_digest = digest
        self.emit({"event": "reloading", "reason": reason})

        windows_before = ad.window_ids()
        info: Optional[ErrorInfo] = None
        stats = None
        neutralized = 0
        kind = "ok"

        # 1) static syntax guard
        try:
            tree = guard.parse(source, self.path)
        except PreviewError as pe:
            info, kind = pe.info, "syntax_error"
            tree = None

        if tree is not None:
            # 2) framework auto-detection
            det = detector.detect(tree)
            if (self.framework_opt == "auto" and det.framework
                    and det.framework != ad.key):
                self.emit({"event": "restart", "from": ad.key, "to": det.framework})
                self._exit_code = RESTART_EXIT_CODE
                ad.stop()
                return
            if det.framework is None and self.framework_opt == "auto":
                info = ErrorInfo("config", "No Tkinter or PyQt (5/6) import found in this file.",
                                 file=self.path)
                kind = "config_error"
            else:
                # 3) neutralise process-terminating calls
                tree, neutralized = guard.sanitize(tree)
                try:
                    code = compile(tree, self.path, "exec")
                except (SyntaxError, ValueError) as exc:
                    info, kind = from_exception(exc, self.path), "syntax_error"
                    code = None
                if code is not None:
                    state = ad.capture_state()
                    self._enter_script_env()
                    self._purge_local_modules()
                    globs = {"__name__": "__main__", "__file__": self.path,
                             "__builtins__": builtins, "__package__": None,
                             guard.NOEXIT_NAME: guard.noexit}
                    # 4) lifecycle monkey-patching + off-screen build
                    try:
                        with ad.patched():
                            ad.begin_build()
                            try:
                                exec(code, globs)
                            except SystemExit:
                                pass
                        # 5) atomic UI swap + state restore
                        stats = ad.commit(state)
                    except PreviewError as pe:
                        info, kind = pe.info, "config_error"
                    except BaseException as exc:      # noqa: BLE001 - user code
                        info, kind = from_exception(exc, self.path), "runtime_error"
                    if info is not None:
                        ad.abort_build()

        self._finish(kind, reason, t_detect, token, mtime, neutralized, stats, info,
                     windows_before)

    def _finish(self, kind, reason, t_detect, token, mtime, neutralized, stats, info,
                windows_before=()):
        ad = self.adapter
        if info is not None:
            ad.show_error(info)
        res = self.probe.stop(token)
        now = time.perf_counter()
        self.cycle += 1
        recovery = None
        if kind != "ok" and windows_before:
            recovery = ad.window_ids() == windows_before
        record = {
            "timestamp": _dt.datetime.now().isoformat(timespec="milliseconds"),
            "cycle": self.cycle,
            "framework": ad.key,
            "file": os.path.basename(self.path),
            "kind": kind,
            "trigger": reason,
            "reload_latency_ms": round((now - t_detect) * 1000, 2),
            "save_to_render_ms": round((time.time() - mtime) * 1000, 2) if mtime else None,
            **res,
            "state_captured": stats.captured if stats else 0,
            "state_restored": stats.restored if stats else 0,
            "state_retention_pct": stats.retention_pct if stats else None,
            "neutralized_exits": neutralized,
            "error_recovery_ok": recovery,
        }
        self.metrics.write(record)
        if info is not None:
            ev = info.to_event()
            ev["metrics"] = record
            self.emit(ev)
        else:
            self.emit({"event": "reloaded", "metrics": record})
        for fn in list(self.record_listeners):
            try:
                fn(record)
            except Exception:
                import traceback
                traceback.print_exc()

    def handle_runtime_error(self, info: ErrorInfo) -> None:
        """Exceptions raised later, inside event callbacks of the running preview."""
        self.adapter.show_error(info)
        self.emit(info.to_event())
