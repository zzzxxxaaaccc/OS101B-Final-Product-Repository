"""Adapter Pattern: one interface, one adapter per GUI toolkit."""
from __future__ import annotations

import abc
import contextlib
from typing import Callable, Optional, Tuple

from ..errors import ErrorInfo
from ..snapshot import RestoreStats


class Adapter(abc.ABC):
    key: str = ""

    def __init__(self, topmost: bool = False) -> None:
        self.topmost = topmost
        self.engine = None

    # -- lifecycle ---------------------------------------------------------
    @abc.abstractmethod
    def start(self, engine) -> int:
        """Create the persistent host and run the *real* blocking event loop."""

    @abc.abstractmethod
    def stop(self) -> None:
        """Ask the native event loop to finish."""

    @abc.abstractmethod
    def schedule(self, ms: int, fn: Callable[[], None]) -> None:
        """Run fn on the GUI thread after ms milliseconds."""

    # -- build pipeline ----------------------------------------------------
    @abc.abstractmethod
    def patched(self) -> contextlib.AbstractContextManager:
        """Lifecycle monkey-patching active only while user code is built."""

    @abc.abstractmethod
    def begin_build(self) -> None: ...

    @abc.abstractmethod
    def capture_state(self) -> dict:
        """Snapshot user-typed input values from the live (old) windows."""

    @abc.abstractmethod
    def commit(self, state: dict) -> RestoreStats:
        """Atomic UI swap: show the new windows, restore state, drop the old ones."""

    @abc.abstractmethod
    def abort_build(self) -> None:
        """Discard partially built windows; the last valid UI stays visible."""

    # -- errors ------------------------------------------------------------
    @abc.abstractmethod
    def show_error(self, info: ErrorInfo) -> None: ...

    # -- introspection (used by telemetry / benchmark) ----------------------
    @abc.abstractmethod
    def window_ids(self) -> Tuple[int, ...]: ...

    @abc.abstractmethod
    def fill_probe(self, tag: str) -> int:
        """Type a probe value into every text field. Returns the field count."""


def create_adapter(framework: str, topmost: bool = False) -> Adapter:
    if framework == "tkinter":
        from .tk_adapter import TkAdapter
        return TkAdapter(topmost=topmost)
    if framework in ("pyqt5", "pyqt6"):
        from .qt_adapter import QtAdapter
        return QtAdapter("PyQt5" if framework == "pyqt5" else "PyQt6", topmost=topmost)
    raise ValueError(f"unsupported framework: {framework}")
