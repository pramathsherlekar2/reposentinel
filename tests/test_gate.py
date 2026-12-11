import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ranker import verdict


REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "repocheck.py"
READY = "READY FOR HUMAN REVIEW"


def run_script(*args):
    return subprocess.run(
        [sys.executable, os.fspath(SCRIPT), *map(os.fspath, args)],
        cwd=REPO_ROOT,
        capture_output=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )


class VerdictTests(unittest.TestCase):
    def test_verdict_for_each_severity(self):
        cases = (
            ((), READY),
            (("low",), READY),
            (("low", "medium"), "NEEDS REVIEW"),
            (("high",), "NEEDS REVIEW"),
            (("low", "high", "critical"), "BLOCK"),
        )
        for severities, expected in cases:
            with self.subTest(severities=severities):
                ranked = [{"severity": severity} for severity in severities]
                self.assertEqual(verdict(ranked), expected)

    def test_verdict_in_json_and_on_first_line(self):
        for folder, expected in (("samples/good", READY), ("samples/bad", "NEEDS REVIEW")):
            with self.subTest(folder=folder):
                data = json.loads(run_script(folder, "--json").stdout)
                self.assertEqual(data["verdict"], expected)
                for flags in ((), ("--note",)):
                    first = run_script(folder, *flags).stdout.split("\n")[0]
                    self.assertEqual(first, f"Verdict: {expected}")


class FailOnTests(unittest.TestCase):
    def check_exit_codes(self, folder, expected):
        for level, code in expected.items():
            with self.subTest(folder=str(folder), level=level):
                proc = run_script(folder, "--fail-on", level)
                self.assertEqual(proc.returncode, code, proc.stderr)
                self.assertTrue(proc.stdout.startswith("Verdict: "))

    def test_low_findings_only(self):
        self.check_exit_codes(
            "samples/good", {"critical": 0, "high": 0, "medium": 0, "low": 1}
        )

    def test_high_finding(self):
        self.check_exit_codes(
            "samples/bad", {"critical": 0, "high": 1, "medium": 1, "low": 1}
        )

    def test_committed_env_blocks(self):
        if shutil.which("git") is None:
            self.skipTest("git is not installed")
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / ".env").write_bytes(b"KEY=fake")
            for args in (
                ["init", "-q"],
                ["add", "-f", ".env"],
                ["-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "init"],
            ):
                subprocess.run(["git", "-C", temp, *args], check=True)

            self.check_exit_codes(temp, {"critical": 1})
            data = json.loads(run_script(temp, "--json").stdout)
            self.assertEqual(data["verdict"], "BLOCK")

    def test_without_the_flag_findings_do_not_fail(self):
        self.assertEqual(run_script("samples/bad").returncode, 0)

    def test_unknown_level_is_a_bad_argument(self):
        self.assertEqual(run_script("samples/good", "--fail-on", "severe").returncode, 2)


if __name__ == "__main__":
    unittest.main()
