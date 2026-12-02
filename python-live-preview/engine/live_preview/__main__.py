"""CLI:  python -m live_preview path/to/app.py [options]"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile

from .engine import RESTART_EXIT_CODE, Engine


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="live_preview",
                                description="Real-time Tkinter / PyQt live previewing engine")
    p.add_argument("target", help="Python GUI script to preview")
    p.add_argument("--framework", choices=["auto", "tkinter", "pyqt5", "pyqt6"], default="auto")
    p.add_argument("--no-watch", action="store_true", help="only reload on stdin commands")
    p.add_argument("--poll", action="store_true", help="force mtime polling instead of watchfiles")
    p.add_argument("--topmost", action="store_true", help="keep the preview above other windows")
    p.add_argument("--debounce-ms", type=int, default=40)
    p.add_argument("--metrics", metavar="CSV", help="append per-reload telemetry to this CSV file")
    p.add_argument("--benchmark", type=int, metavar="N", default=0,
                   help="run N automated save-and-reload cycles on a temp copy, then exit")
    p.add_argument("--managed", action="store_true",
                   help="launched by the VS Code extension (reads commands on stdin)")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    target = os.path.abspath(args.target)
    tmpdir = None
    metrics = args.metrics
    if args.benchmark:
        tmpdir = tempfile.mkdtemp(prefix="lp-bench-")
        copy = os.path.join(tmpdir, os.path.basename(target))
        shutil.copy2(target, copy)
        target = copy
        metrics = metrics or os.path.join(os.getcwd(), "lp-benchmark.csv")
        if os.path.exists(metrics):
            os.remove(metrics)
    engine = Engine(target, framework=args.framework, metrics_path=metrics,
                    watch=not args.no_watch, force_poll=args.poll, topmost=args.topmost,
                    managed=args.managed, debounce_ms=args.debounce_ms)
    if args.benchmark:
        from .benchmark import Benchmark
        Benchmark(engine, args.benchmark)
    try:
        code = engine.run()
    finally:
        if tmpdir:
            shutil.rmtree(tmpdir, ignore_errors=True)
    if code == RESTART_EXIT_CODE:                       # GUI framework changed in the file
        cmd = [sys.executable, "-m", "live_preview", *(argv if argv is not None else sys.argv[1:])]
        if os.name == "nt":
            return subprocess.call(cmd)
        os.execv(sys.executable, cmd)
    return code


if __name__ == "__main__":
    sys.exit(main())
