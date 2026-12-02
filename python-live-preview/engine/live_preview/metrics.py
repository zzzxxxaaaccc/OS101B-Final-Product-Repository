"""Automated system profiler & telemetry logger (thesis: Research Instrument 2)."""
from __future__ import annotations

import csv
import json
import os
import statistics
import time
from typing import Dict, List, Optional

try:  # psutil is the documented profiler dependency, but stay usable without it
    import psutil  # type: ignore
except Exception:  # pragma: no cover
    psutil = None  # type: ignore


class ResourceProbe:
    """CPU % (of one core, over a window) and RSS (MB) of this process."""

    def __init__(self) -> None:
        self._p = psutil.Process() if psutil else None
        self.peak_rss_mb = 0.0

    def _cpu_seconds(self) -> float:
        if self._p:
            t = self._p.cpu_times()
            return t.user + t.system
        return time.process_time()

    def rss_mb(self) -> float:
        rss = 0.0
        if self._p:
            rss = self._p.memory_info().rss / (1024 * 1024)
        else:
            try:
                with open("/proc/self/statm") as fh:
                    pages = int(fh.read().split()[1])
                rss = pages * os.sysconf("SC_PAGE_SIZE") / (1024 * 1024)
            except Exception:
                try:
                    import resource
                    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
                except Exception:
                    rss = 0.0
        self.peak_rss_mb = max(self.peak_rss_mb, rss)
        return rss

    def start(self):
        return time.perf_counter(), self._cpu_seconds()

    def stop(self, token) -> Dict[str, float]:
        wall0, cpu0 = token
        wall = max(time.perf_counter() - wall0, 1e-9)
        cpu = max(self._cpu_seconds() - cpu0, 0.0)
        return {
            "cpu_percent": round(100.0 * cpu / wall, 2),
            "rss_mb": round(self.rss_mb(), 2),
            "peak_rss_mb": round(self.peak_rss_mb, 2),
        }


FIELDS = [
    "timestamp", "cycle", "framework", "file", "kind", "trigger",
    "reload_latency_ms", "save_to_render_ms", "cpu_percent", "rss_mb",
    "peak_rss_mb", "state_captured", "state_restored", "state_retention_pct",
    "neutralized_exits", "error_recovery_ok",
]


class MetricsLogger:
    def __init__(self, csv_path: Optional[str]) -> None:
        self.csv_path = csv_path
        self.records: List[dict] = []
        self._header_written = False
        if csv_path:
            os.makedirs(os.path.dirname(os.path.abspath(csv_path)), exist_ok=True)

    def write(self, record: dict) -> None:
        self.records.append(record)
        if not self.csv_path:
            return
        new = not os.path.exists(self.csv_path) or not self._header_written
        with open(self.csv_path, "a", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=FIELDS, extrasaction="ignore")
            if new and os.path.getsize(self.csv_path) == 0:
                w.writeheader()
            w.writerow(record)
        self._header_written = True

    # ---- summary ---------------------------------------------------------
    @staticmethod
    def _stats(values: List[float]) -> Optional[dict]:
        if not values:
            return None
        values = sorted(values)
        p95 = values[min(len(values) - 1, int(round(0.95 * (len(values) - 1))))]
        return {"n": len(values), "mean": round(statistics.fmean(values), 2),
                "median": round(statistics.median(values), 2), "p95": round(p95, 2),
                "min": round(values[0], 2), "max": round(values[-1], 2)}

    def summary(self) -> dict:
        ok = [r for r in self.records if r["kind"] == "ok"]
        err = [r for r in self.records if r["kind"] != "ok"]
        cap = sum(r["state_captured"] for r in ok)
        res = sum(r["state_restored"] for r in ok)
        rec = [r["error_recovery_ok"] for r in err if r["error_recovery_ok"] is not None]
        return {
            "reload_latency_ms": self._stats([r["reload_latency_ms"] for r in ok]),
            "save_to_render_ms": self._stats([r["save_to_render_ms"] for r in ok]),
            "error_overlay_response_ms": self._stats([r["reload_latency_ms"] for r in err]),
            "cpu_percent": self._stats([r["cpu_percent"] for r in ok]),
            "rss_mb": self._stats([r["rss_mb"] for r in ok]),
            "peak_rss_mb": max([r["peak_rss_mb"] for r in self.records], default=None),
            "state_retention_pct": round(100.0 * res / cap, 2) if cap else None,
            "error_recovery_rate_pct": round(100.0 * sum(bool(x) for x in rec) / len(rec), 2) if rec else None,
            "successful_reloads": len(ok),
            "error_cycles": len(err),
        }

    def write_summary(self, extra: Optional[dict] = None) -> Optional[str]:
        data = self.summary()
        if extra:
            data.update(extra)
        if not self.csv_path:
            return None
        path = os.path.splitext(self.csv_path)[0] + ".summary.json"
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
        return path
