"""File-system observation. Uses ``watchfiles`` when installed, else mtime polling."""
from __future__ import annotations

import os
import threading
import time
from typing import Callable, Dict, Optional

try:
    import watchfiles  # type: ignore
except Exception:  # pragma: no cover
    watchfiles = None  # type: ignore

IGNORED_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", "env",
                ".idea", ".vscode", "site-packages", "dist", "build", ".live-preview"}

# callback(path, t_detect_perf_counter)
Callback = Callable[[str, float], None]


def _ignored(path: str) -> bool:
    parts = set(os.path.normpath(path).split(os.sep))
    return bool(parts & IGNORED_DIRS)


def _scan(root: str) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORED_DIRS]
        for fn in filenames:
            if fn.endswith(".py"):
                p = os.path.join(dirpath, fn)
                try:
                    out[p] = os.stat(p).st_mtime_ns
                except OSError:
                    pass
    return out


class FileWatcher(threading.Thread):
    def __init__(self, root: str, callback: Callback, *, force_poll: bool = False,
                 debounce_ms: int = 60, poll_interval: float = 0.1) -> None:
        super().__init__(name="lp-file-watcher", daemon=True)
        self.root = os.path.abspath(root)
        self.callback = callback
        self.debounce_ms = debounce_ms
        self.poll_interval = poll_interval
        self.use_watchfiles = bool(watchfiles) and not force_poll
        self._stop_event = threading.Event()

    @property
    def backend(self) -> str:
        return "watchfiles" if self.use_watchfiles else "polling"

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        if self.use_watchfiles:
            try:
                self._run_watchfiles()
                return
            except Exception:
                self.use_watchfiles = False
        self._run_polling()

    def _run_watchfiles(self) -> None:
        for changes in watchfiles.watch(  # type: ignore[union-attr]
                self.root, stop_event=self._stop_event, debounce=self.debounce_ms,
                step=20, recursive=True, yield_on_timeout=False):
            t = time.perf_counter()
            for _change, path in changes:
                if path.endswith(".py") and not _ignored(path):
                    self.callback(path, t)

    def _run_polling(self) -> None:
        known = _scan(self.root)
        while not self._stop_event.wait(self.poll_interval):
            current = _scan(self.root)
            t = time.perf_counter()
            for p, m in current.items():
                if known.get(p) != m:
                    self.callback(p, t)
            known = current
