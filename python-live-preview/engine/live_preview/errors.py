"""Structured error information shared by the guard, engine and overlays."""
from __future__ import annotations

import os
import traceback
from dataclasses import dataclass, asdict
from types import TracebackType
from typing import Optional

_ENGINE_DIR = os.path.dirname(os.path.abspath(__file__))


@dataclass
class ErrorInfo:
    kind: str                       # "syntax" | "runtime" | "config"
    message: str
    line: Optional[int] = None
    column: Optional[int] = None
    traceback: str = ""
    file: str = ""

    @property
    def title(self) -> str:
        label = {"syntax": "Syntax Error", "runtime": "Runtime Error",
                 "config": "Preview Error"}.get(self.kind, "Error")
        where = f" (line {self.line})" if self.line else ""
        return f"{label}{where}"

    @property
    def body(self) -> str:
        text = self.traceback.strip() or self.message
        return text

    def to_event(self) -> dict:
        d = asdict(self)
        d["event"] = "error"
        return d


class PreviewError(Exception):
    """Raised by the engine when a build must be rejected."""

    def __init__(self, info: ErrorInfo):
        super().__init__(info.message)
        self.info = info


def _same_file(a: str, b: str) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def from_syntax_error(exc: SyntaxError, path: str) -> ErrorInfo:
    text = (exc.text or "").rstrip("\n")
    detail = exc.msg or "invalid syntax"
    tb = f'File "{path}", line {exc.lineno}\n'
    if text:
        tb += f"    {text.strip()}\n"
    tb += f"SyntaxError: {detail}"
    return ErrorInfo("syntax", detail, exc.lineno, exc.offset, tb, path)


def from_exception(exc: BaseException, path: str,
                   tb: Optional[TracebackType] = None) -> ErrorInfo:
    tb = tb if tb is not None else exc.__traceback__
    frames = [f for f in traceback.extract_tb(tb)
              if not os.path.abspath(f.filename).startswith(_ENGINE_DIR)]
    line = None
    for f in reversed(frames):
        if _same_file(f.filename, path):
            line = f.lineno
            break
    text = "Traceback (most recent call last):\n" if frames else ""
    text += "".join(traceback.format_list(frames))
    text += "".join(traceback.format_exception_only(type(exc), exc))
    msg = f"{type(exc).__name__}: {exc}"
    return ErrorInfo("runtime", msg, line, None, text, path)
