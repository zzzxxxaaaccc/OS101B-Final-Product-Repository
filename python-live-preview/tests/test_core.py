"""Display-free tests: guard, detector, snapshot, metrics, watcher, engine orchestration."""
import ast
import builtins
import contextlib
import os
import sys
import tempfile
import textwrap
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "engine"))

from live_preview import detector, guard, snapshot                     # noqa: E402
from live_preview.adapters import base as adapter_base                  # noqa: E402
from live_preview.engine import Engine                                  # noqa: E402
from live_preview.errors import ErrorInfo, PreviewError                 # noqa: E402
from live_preview.metrics import MetricsLogger                          # noqa: E402
from live_preview.watcher import FileWatcher                            # noqa: E402


class GuardTests(unittest.TestCase):
    def test_syntax_guard_reports_line(self):
        with self.assertRaises(PreviewError) as cm:
            guard.parse("x = 1\ndef f(:\n    pass\n", "a.py")
        self.assertEqual(cm.exception.info.kind, "syntax")
        self.assertEqual(cm.exception.info.line, 2)

    def run_src(self, src):
        tree, n = guard.sanitize(guard.parse(textwrap.dedent(src), "a.py"))
        g = {"__name__": "__main__", guard.NOEXIT_NAME: guard.noexit}
        exec(compile(tree, "a.py", "exec"), g)
        return g, n

    def test_neutralizes_exit_variants(self):
        g, n = self.run_src("""
            import sys, os
            import sys as s
            from sys import exit as bye
            sys.exit(1)
            s.exit()
            bye(2)
            exit()
            quit()
            os._exit(3)
            try:
                raise SystemExit(4)
            finally:
                pass
            reached = True
        """)
        self.assertTrue(g["reached"])
        self.assertEqual(n, 7)

    def test_user_defined_quit_is_untouched(self):
        g, n = self.run_src("""
            calls = []
            def quit():
                calls.append(1)
            quit()
        """)
        self.assertEqual(g["calls"], [1])
        self.assertEqual(n, 0)

    def test_other_calls_untouched(self):
        _, n = self.run_src("print('hi')\nx = max(1, 2)")
        self.assertEqual(n, 0)


class DetectorTests(unittest.TestCase):
    def d(self, src):
        return detector.detect(ast.parse(src)).framework

    def test_frameworks(self):
        self.assertEqual(self.d("import tkinter as tk"), "tkinter")
        self.assertEqual(self.d("from tkinter import ttk"), "tkinter")
        self.assertEqual(self.d("from PyQt5.QtWidgets import QWidget"), "pyqt5")
        self.assertEqual(self.d("import PyQt6.QtWidgets"), "pyqt6")
        self.assertIsNone(self.d("import os"))

    def test_first_import_wins(self):
        det = detector.detect(ast.parse("import PyQt6.QtCore\nimport tkinter"))
        self.assertEqual(det.framework, "pyqt6")
        self.assertEqual(det.all_found, ("pyqt6", "tkinter"))

    def test_text_fallback(self):
        self.assertEqual(detector.detect_from_text("from PyQt5 import (\n"), "pyqt5")


class SnapshotTests(unittest.TestCase):
    def test_keys_and_modified_only(self):
        items = [(0, "Entry", None, "a"), (0, "Entry", None, "b"), (0, "Entry", "user", "c")]
        keys = [k for k, _ in snapshot.assign_keys(items)]
        self.assertEqual(keys, ["w0:Entry#0", "w0:Entry#1", "w0:Entry:user"])
        m = snapshot.SnapshotManager()
        m.set_baselines([snapshot.FieldState("w0:Entry#0", "default"),
                         snapshot.FieldState("w0:Entry#1", "")])
        cap = m.capture([snapshot.FieldState("w0:Entry#0", "default"),
                         snapshot.FieldState("w0:Entry#1", "typed")])
        self.assertEqual(list(cap), ["w0:Entry#1"])      # untouched default not carried over

    def test_retention(self):
        self.assertIsNone(snapshot.RestoreStats(0, 0).retention_pct)
        self.assertEqual(snapshot.RestoreStats(4, 3).retention_pct, 75.0)


class MetricsTests(unittest.TestCase):
    def test_csv_and_summary(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "m.csv")
            log = MetricsLogger(path)
            base = dict(timestamp="t", framework="tkinter", file="a.py", trigger="watcher",
                        cpu_percent=10, rss_mb=50, peak_rss_mb=60, neutralized_exits=0,
                        save_to_render_ms=100)
            for i, lat in enumerate([100, 200, 300]):
                log.write({**base, "cycle": i, "kind": "ok", "reload_latency_ms": lat,
                           "state_captured": 2, "state_restored": 2, "state_retention_pct": 100,
                           "error_recovery_ok": None})
            log.write({**base, "cycle": 9, "kind": "syntax_error", "reload_latency_ms": 20,
                       "state_captured": 0, "state_restored": 0, "state_retention_pct": None,
                       "error_recovery_ok": True})
            s = log.summary()
            self.assertEqual(s["reload_latency_ms"]["mean"], 200.0)
            self.assertEqual(s["state_retention_pct"], 100.0)
            self.assertEqual(s["error_recovery_rate_pct"], 100.0)
            self.assertTrue(os.path.exists(log.write_summary()))
            self.assertEqual(len(open(path).read().strip().splitlines()), 5)   # header + 4


class WatcherTests(unittest.TestCase):
    def test_polling_detects_save(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "app.py")
            open(f, "w").close()
            hits = []
            w = FileWatcher(d, lambda p, t: hits.append(p), force_poll=True, poll_interval=0.03)
            w.start()
            time.sleep(0.15)
            open(f, "w").write("x=2")
            for _ in range(60):
                if hits:
                    break
                time.sleep(0.05)
            w.stop()
            self.assertTrue(hits and hits[0].endswith("app.py"))


class FakeAdapter(adapter_base.Adapter):
    """Headless stand-in to test the orchestration pipeline."""
    key = "tkinter"

    def __init__(self, topmost=False):
        super().__init__(topmost)
        self.shown = None
        self.errors = []
        self.typed = {}
        self.stopped = False

    def start(self, engine): self.engine = engine; return 0
    def stop(self): self.stopped = True
    def schedule(self, ms, fn): fn()

    @contextlib.contextmanager
    def patched(self):
        builtins._lp_windows = []
        try:
            yield
        finally:
            pass

    def begin_build(self): pass
    def capture_state(self): return dict(self.typed) and {k: snapshot.FieldState(k, v) for k, v in self.typed.items()}

    def commit(self, state):
        if not builtins._lp_windows:
            raise PreviewError(ErrorInfo("config", "no window"))
        self.shown = tuple(builtins._lp_windows)
        return snapshot.RestoreStats(len(state), len(state))

    def abort_build(self): pass
    def show_error(self, info): self.errors.append(info)
    def window_ids(self): return (id(self.shown),) if self.shown else ()
    def fill_probe(self, tag): return 0


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "app.py")
        self.csv = os.path.join(self.tmp.name, "m.csv")
        self._orig = adapter_base.create_adapter
        import live_preview.engine as eng
        self._eng = eng
        eng.create_adapter = lambda fw, topmost=False: FakeAdapter()
        self.out = []

    def tearDown(self):
        self._eng.create_adapter = self._orig
        self.tmp.cleanup()

    def make(self, src):
        open(self.path, "w").write(textwrap.dedent(src))
        e = Engine(self.path, watch=False, metrics_path=self.csv, debounce_ms=0)
        e.emit = self.out.append
        e.adapter = FakeAdapter()
        return e

    def reload(self, e, force=True):
        e.reload("test", time.perf_counter(), force)

    GOOD = """
        if False:
            import tkinter
        import sys
        _lp_windows.append("main")
        sys.exit(0)
    """

    def test_valid_build_commits_and_neutralizes_exit(self):
        e = self.make(self.GOOD)
        self.reload(e)
        self.assertEqual(e.adapter.shown, ("main",))
        ev = [x for x in self.out if x.get("event") == "reloaded"][-1]
        self.assertEqual(ev["metrics"]["kind"], "ok")
        self.assertEqual(ev["metrics"]["neutralized_exits"], 1)

    def test_syntax_error_keeps_last_valid_ui(self):
        e = self.make(self.GOOD)
        self.reload(e)
        before = e.adapter.window_ids()
        open(self.path, "w").write("import tkinter\ndef broken(:\n")
        self.reload(e)
        self.assertEqual(e.adapter.window_ids(), before)           # untouched
        self.assertEqual(e.adapter.errors[-1].kind, "syntax")
        self.assertEqual(e.adapter.errors[-1].line, 2)
        rec = e.metrics.records[-1]
        self.assertEqual(rec["kind"], "syntax_error")
        self.assertTrue(rec["error_recovery_ok"])

    def test_runtime_error_reports_line_and_recovers(self):
        e = self.make(self.GOOD)
        self.reload(e)
        open(self.path, "w").write("if False:\n    import tkinter\nx = 1\n1/0\n")
        self.reload(e)
        info = e.adapter.errors[-1]
        self.assertEqual((info.kind, info.line), ("runtime", 4))
        self.assertEqual(e.metrics.records[-1]["kind"], "runtime_error")
        open(self.path, "w").write(textwrap.dedent(self.GOOD) + "\n# fixed\n")
        self.reload(e)
        self.assertEqual(e.metrics.records[-1]["kind"], "ok")

    def test_unchanged_source_is_deduplicated(self):
        e = self.make(self.GOOD)
        self.reload(e)
        n = len(e.metrics.records)
        self.reload(e, force=False)
        self.assertEqual(len(e.metrics.records), n)

    def test_no_framework_import(self):
        e = self.make("print('hello')\n")
        self.reload(e)
        self.assertEqual(e.metrics.records[-1]["kind"], "config_error")

    def test_framework_switch_requests_restart(self):
        e = self.make("if False:\n    import PyQt6.QtWidgets\n")
        self.reload(e)
        self.assertEqual(e._exit_code, 75)
        self.assertTrue(e.adapter.stopped)

    def test_state_is_forwarded_to_commit(self):
        e = self.make(self.GOOD)
        e.adapter.typed = {"w0:Entry#0": "alice"}
        self.reload(e)
        rec = e.metrics.records[-1]
        self.assertEqual((rec["state_captured"], rec["state_restored"]), (1, 1))

    def test_sibling_modules_are_purged_and_reimported(self):
        helper = os.path.join(self.tmp.name, "helper_mod.py")
        open(helper, "w").write("VALUE = 'one'\n")
        src = """
            if False:
                import tkinter
            import helper_mod
            _lp_windows.append(helper_mod.VALUE)
        """
        e = self.make(src)
        self.reload(e)
        self.assertEqual(e.adapter.shown, ("one",))
        open(helper, "w").write("VALUE = 'two'\n")
        self.reload(e)
        self.assertEqual(e.adapter.shown, ("two",))


if __name__ == "__main__":
    unittest.main(verbosity=2)
