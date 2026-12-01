"""Focused tests for the local fallback; no firmware or network activity."""

import hashlib
import importlib.util
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).with_name("compact.py")
SPEC = importlib.util.spec_from_file_location("compact", SCRIPT)
compact = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(compact)


class CompactTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.cache = Path(self.temporary.name) / "cache"

    def tearDown(self):
        self.temporary.cleanup()

    def raw(self, data):
        return compact.save_raw(data, self.cache)

    def test_raw_restore_exact_and_private(self):
        data = b"\x00binary\xff\r\noriginal\nwithout final newline"
        raw = self.raw(data)
        self.assertEqual(raw["bytes"], len(data))
        self.assertEqual(raw["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(stat.S_IMODE(Path(raw["path"]).stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.cache.stat().st_mode), 0o700)
        restored = Path(self.temporary.name) / "restored"
        compact.retrieve(raw["path"], restored, raw["sha256"])
        self.assertEqual(restored.read_bytes(), data)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            compact.retrieve(raw["path"], restored, "0" * 64)

    def test_logs_exact_line_rle(self):
        data = b"same\r\nsame\r\n\xff\n\xff\nlast"
        report = compact.compact_logs(data, self.raw(data))
        self.assertEqual([run["count"] for run in report["runs"]], [2, 2, 1])
        self.assertEqual(compact.expand_runs(report["runs"]), data)

    def test_json_minification_preserves_lexemes_and_duplicates(self):
        data = b' { "a": 123456789012345678901234567890, "a": -0, "b": 1e9999, "s": " a \\\" b " } \n'
        report = compact.compact_json(data, self.raw(data))
        rendered = compact.render_report(report)
        self.assertIn('"value":{"a":123456789012345678901234567890,"a":-0,"b":1e9999,"s":" a \\\" b "}', rendered)
        self.assertEqual(Path(report["raw"]["path"]).read_bytes(), data)
        self.assertEqual(report["status"], "ok")

    def test_json_projection_counts_every_omitted_member(self):
        data = b'{"keep":{"x": 1},"omit":2,"keep":3,"other":4}'
        report = compact.compact_json(data, self.raw(data), ["keep"])
        self.assertEqual(report["omitted_count"], 2)
        self.assertIn('"value":{"keep":{"x":1},"keep":3}', compact.render_report(report))
        self.assertTrue(report["projected"])

    def test_json_invalid_falls_back_without_invention(self):
        for data in (b'{broken', b'{"x":NaN}', b'Infinity', b'\xff'):
            with self.subTest(data=data):
                report = compact.compact_json(data, self.raw(data))
                self.assertEqual(report["status"], "raw_fallback")
                self.assertNotIn("value", json.loads(compact.render_report(report)))
                self.assertEqual(Path(report["raw"]["path"]).read_bytes(), data)
        projected = compact.compact_json(b"[1,2]", self.raw(b"[1,2]"), ["x"])
        self.assertEqual(projected["status"], "raw_fallback")

    def test_tests_retains_all_failures_warnings_and_context(self):
        context = (b"WARNING: unstable fixture\n  continuation\nTraceback (most recent call last):\n"
                   b'  File "case.py", line 9\n    assert actual == expected\nAssertionError: mismatch\nFAIL: case\n')
        data = b"PASS: first\ntest_second ... ok\n" + context + b"PASS: final\n"
        report = compact.compact_tests(data, self.raw(data))
        self.assertEqual(report["passed"], 3)
        self.assertEqual(compact.expand_runs(report["retained"]), context)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["warning_lines"], 1)
        self.assertEqual(Path(report["raw"]["path"]).read_bytes(), data)

    def test_test_verdicts_do_not_confuse_fault_injection_or_json_diagnostics(self):
        diagnostic = b'API_JSON {"failed":2,"error":"task_unavailable"}\n'
        counts = b"157 checks, 0 failed\n0 failures, 0 errors\n"
        passes = (b"PASS: handles allocation/read failure\nPASS native sensor errors\n"
                  b"V1 wire: invalid input rejection PASS\n")
        data = counts + passes + diagnostic
        report = compact.compact_tests(data, self.raw(data))
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["passed"], 3)
        self.assertEqual(report["failure_lines"], 0)
        self.assertEqual(compact.expand_runs(report["retained"]), counts + diagnostic)
        for actual in (b"1 failed, 8 passed\n", b"FAILURES: 1\n", b"case.py::test_real FAILED [100%]\n",
                       b"ERROR: expected PASS\n"):
            with self.subTest(actual=actual):
                failed = compact.compact_tests(data + actual, self.raw(data + actual))
                self.assertEqual(failed["status"], "failed")
                self.assertIn(actual, compact.expand_runs(failed["retained"]))
        warned = compact.compact_tests(data + b"WARNING: inspect fixture\n", self.raw(data))
        self.assertEqual(warned["status"], "warning")
        self.assertIn(b"WARNING: inspect fixture", compact.expand_runs(warned["retained"]))

    def test_command_failure_exit_and_literal_arguments(self):
        literal = "$(touch should-not-exist); spaces ' quotes $HOME"
        program = "import sys; print(sys.argv[1]); print('ERROR: deliberate', file=sys.stderr); sys.exit(7)"
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "command", "--cache-dir", str(self.cache), "--",
             sys.executable, "-c", program, literal], capture_output=True, check=False)
        self.assertEqual(result.returncode, 7)
        report = json.loads(result.stdout)
        self.assertEqual(report["returncode"], 7)
        self.assertFalse(report["success"])
        self.assertEqual(report["status"], "failed")
        raw = Path(report["raw"]["path"]).read_bytes()
        self.assertIn(literal.encode(), raw)
        self.assertIn(b"ERROR: deliberate", raw)
        self.assertTrue(report["capture_complete"])

    def test_command_display_cap_preserves_critical_visibility_and_raw(self):
        program = "print('ordinary\\n' * 100, end=''); print('WARNING: inspect'); print('ERROR: failed'); print('  trace context')"
        report = compact.run_command([sys.executable, "-c", program], self.cache, max_display_lines=2)
        shown = "".join(line.get("line", "") for line in report["display"]["lines"])
        self.assertIn("WARNING: inspect", shown)
        self.assertIn("ERROR: failed", shown)
        self.assertGreater(report["display"]["omitted_lines"], 0)
        self.assertEqual(report["display"]["critical_lines_omitted"], 0)
        raw = Path(report["raw"]["path"]).read_bytes()
        self.assertIn(b"  trace context", raw)
        self.assertEqual(hashlib.sha256(raw).hexdigest(), report["raw"]["sha256"])

    def test_explicit_capture_cap_is_visible_and_bounded(self):
        program = "import os; os.write(1, b'x' * 100000); raise SystemExit(9)"
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "command", "--cache-dir", str(self.cache),
             "--max-capture-bytes", "1000", "--", sys.executable, "-c", program],
            capture_output=True, check=False)
        self.assertEqual(result.returncode, 125)
        report = json.loads(result.stdout)
        self.assertFalse(report["capture_complete"])
        self.assertFalse(report["original_exit_status_available"])
        self.assertFalse(report["success"])
        self.assertEqual(report["status"], "capture_limit_exceeded")
        self.assertEqual(report["raw"]["bytes"], 1001)
        self.assertEqual(Path(report["raw"]["path"]).read_bytes(), b"x" * 1001)


if __name__ == "__main__":
    unittest.main()
