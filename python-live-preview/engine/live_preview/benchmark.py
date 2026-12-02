"""Automated save-and-reload benchmark (thesis: Automated Technical Benchmarking).

Runs ``cycles`` real save->watch->reload cycles against a *copy* of the target.
Every 10th cycle injects a syntax error to measure overlay response time and
verify non-destructive error recovery. Before each valid cycle a probe string
is typed into every text field so state-retention accuracy can be measured.
"""
from __future__ import annotations

import time
from typing import Optional

from .engine import Engine

ERROR_EVERY = 10
SETTLE_MS = 150
TIMEOUT_MS = 3000


class Benchmark:
    def __init__(self, engine: Engine, cycles: int) -> None:
        self.engine = engine
        self.cycles = cycles
        self.i = 0
        self._source: Optional[str] = None
        self._awaiting = False
        self._token = 0
        engine.record_listeners.append(self._on_record)

    def _on_record(self, record: dict) -> None:
        if record["trigger"] == "initial" and self._source is None:
            with open(self.engine.path, "r", encoding="utf-8") as fh:
                self._source = fh.read()
            self.engine.adapter.schedule(SETTLE_MS, self._step)
            return
        if self._awaiting:
            self._awaiting = False
            self._token += 1
            self.engine.adapter.schedule(SETTLE_MS, self._step)

    def _step(self) -> None:
        eng = self.engine
        self.i += 1
        if self.i > self.cycles:
            path = eng.metrics.write_summary({"cycles": self.cycles, "framework": eng.adapter.key})
            eng.emit({"event": "benchmark_done", "summary": eng.metrics.summary(), "summary_file": path})
            eng.adapter.stop()
            return
        if self.i % ERROR_EVERY == 0:
            text = self._source + "\ndef broken(:\n    pass\n"
        else:
            eng.adapter.fill_probe(f"probe{self.i}")
            text = self._source + f"\n# lp-benchmark cycle {self.i}\n"
        self._awaiting = True
        with open(eng.path, "w", encoding="utf-8") as fh:
            fh.write(text)
        token = self._token
        eng.adapter.schedule(TIMEOUT_MS, lambda: self._timeout(token))

    def _timeout(self, token: int) -> None:
        if self._awaiting and token == self._token:       # watcher missed it
            self.engine.request_reload("benchmark-fallback", force=True)
