"""State Snapshot Manager (transient input preservation).

Only values the *user typed* are carried across a reload. Each field's default
value from the previous build is remembered (``baseline``); a field is treated
as user-modified only if it differs from that baseline. This lets a developer
edit a default value in code and see it, while typed text is retained.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Tuple


@dataclass
class FieldState:
    key: str
    value: str
    cursor: Optional[int] = None


@dataclass
class RestoreStats:
    captured: int = 0
    restored: int = 0

    @property
    def retention_pct(self) -> Optional[float]:
        if self.captured == 0:
            return None
        return round(100.0 * self.restored / self.captured, 2)


def assign_keys(items: Iterable[Tuple[int, str, Optional[str], object]]
                ) -> List[Tuple[str, object]]:
    """items: (window_index, class_name, explicit_name_or_None, widget).

    Explicitly named widgets get stable name-based keys; the rest are keyed by
    class + ordinal inside their window.
    """
    counter: Counter = Counter()
    out: List[Tuple[str, object]] = []
    for wi, cls, name, obj in items:
        if name:
            key = f"w{wi}:{cls}:{name}"
        else:
            n = counter[(wi, cls)]
            counter[(wi, cls)] += 1
            key = f"w{wi}:{cls}#{n}"
        out.append((key, obj))
    return out


class SnapshotManager:
    def __init__(self) -> None:
        self.baselines: Dict[str, str] = {}

    def capture(self, fields: Iterable[FieldState]) -> Dict[str, FieldState]:
        """Keep only fields whose value differs from their last default."""
        modified: Dict[str, FieldState] = {}
        for f in fields:
            if f.value != self.baselines.get(f.key, ""):
                modified[f.key] = f
        return modified

    def set_baselines(self, fields: Iterable[FieldState]) -> None:
        self.baselines = {f.key: f.value for f in fields}
