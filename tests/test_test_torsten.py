"""Exercise the test launcher without compiling or running Stan models."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class TestLauncher(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="torsten-launcher-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        shutil.copyfile(ROOT / "test-torsten.sh", self.root / "test-torsten.sh")
        self.math = self.root / "cmdstan/stan/lib/stan_math"
        self.math.mkdir(parents=True)
        self.log = self.root / "calls"
        self.runner = self.math / "runTests.py"
        self.runner.write_text(
            '#!/bin/sh\n'
            'printf "%s\\n" "$PWD" "$*" >> "$CALL_LOG"\n'
            'exit "$RUNNER_STATUS"\n'
        )
        self.runner.chmod(0o755)

    def launch(self, *args, status=0):
        return subprocess.run(
            ["bash", "test-torsten.sh", *args], cwd=self.root,
            env={**os.environ, "CALL_LOG": str(self.log),
                 "RUNNER_STATUS": str(status)},
            capture_output=True, text=True, timeout=10,
        )

    def test_success_preserves_runner_arguments_and_directory(self):
        result = self.launch("-u")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.log.read_text().splitlines(),
                         [str(self.math), "-j3 stan/math/torsten/test/unit"])

    def test_runner_failure_is_not_reported_as_success(self):
        result = self.launch("--unit", status=7)
        self.assertEqual(result.returncode, 7, result.stderr)

    def test_missing_runner_is_not_reported_as_success(self):
        self.runner.unlink()
        result = self.launch("-u")
        self.assertEqual(result.returncode, 127, result.stderr)

    def test_failed_directory_change_does_not_run_another_runner(self):
        shutil.rmtree(self.root / "cmdstan")
        fallback = self.root / "runTests.py"
        fallback.write_text('#!/bin/sh\ntouch "$CALL_LOG"\n')
        fallback.chmod(0o755)
        result = self.launch("-u")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.log.exists())

    def test_first_failure_stops_repeated_unit_options(self):
        result = self.launch("-u", "--unit", status=7)
        self.assertEqual(result.returncode, 7, result.stderr)
        self.assertEqual(len(self.log.read_text().splitlines()), 2)

    def test_help_does_not_start_tests(self):
        result = self.launch("--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--unit", result.stdout)
        self.assertFalse(self.log.exists())


if __name__ == "__main__":
    unittest.main()
