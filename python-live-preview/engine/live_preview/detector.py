"""Framework auto-detector: inspects import declarations of the target script."""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from typing import Optional

TKINTER = "tkinter"
PYQT5 = "pyqt5"
PYQT6 = "pyqt6"
KNOWN = (TKINTER, PYQT5, PYQT6)

_ROOTS = {"tkinter": TKINTER, "PyQt5": PYQT5, "PyQt6": PYQT6}


@dataclass
class Detection:
    framework: Optional[str]          # one of KNOWN or None
    all_found: tuple = ()             # every framework seen, in source order


def detect(tree: ast.AST) -> Detection:
    found = []
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names = [node.module]
        for n in names:
            fw = _ROOTS.get(n.split(".")[0])
            if fw:
                found.append((node.lineno, fw))
    found.sort()
    ordered = []
    for _, fw in found:
        if fw not in ordered:
            ordered.append(fw)
    return Detection(ordered[0] if ordered else None, tuple(ordered))


def detect_from_text(source: str) -> Optional[str]:
    """Regex fallback used only to choose a host when the file cannot be parsed."""
    best = None
    for m in re.finditer(r"\b(PyQt6|PyQt5|tkinter)\b", source):
        fw = _ROOTS[m.group(1)]
        best = fw
        break
    return best
