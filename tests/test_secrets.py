import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from checks import ONE_MIB, review
from inventory import collect
from ranker import rank, verdict


REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "repocheck.py"
TITLE = "Possible secret in code"

# All FAKE, and assembled here so no secret-shaped text is stored in the repo.
AWS = "AKIA" + "FAKE" * 4
GITHUB = "ghp_" + "Fake0" * 5
SK = "sk-" + "Fake1" * 5
KEY_HEADER = "-----BEGIN " + "RSA PRIVATE KEY-----"
PASSWORD = "Zq9x" + "-fake-password"
FULL_VALUES = (AWS, GITHUB, SK, KEY_HEADER, PASSWORD)


class SecretTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = (Path(temp.name) / "project").resolve()
        self.root.mkdir()

    def put(self, relative, text, encoding="utf-8"):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode(encoding))

    def secrets(self):
        ranked = rank(review(collect(self.root)))
        return [item for item in ranked if item["title"] == TITLE]

    def evidence(self):
        return sorted(item["evidence"] for item in self.secrets())

    def test_each_pattern_with_line_number_and_mask(self):
        self.put("src/app.py", "\n".join([
            "# settings",
            f"AWS = '{AWS}'",
            f"x = {GITHUB}",
            f"key: {SK}",
            KEY_HEADER,
            f'DB_PASSWORD = "{PASSWORD}"',
        ]))
        self.assertEqual(self.evidence(), [
            "src/app.py:2 AKIA****",
            "src/app.py:3 ghp_****",
            "src/app.py:4 sk-F****",
            "src/app.py:5 ----****",
            "src/app.py:6 Zq9x****",
        ])
        for item in self.secrets():
            self.assertEqual((item["severity"], item["score"]), ("critical", 10))
            self.assertIn("docs/ENV_GUIDE.md", " ".join(item["steps"]))
            self.assertEqual(item["steps"][-1], "Done when: re-run RepoSentinel and this finding is gone.")

    def test_quoted_assignment_styles(self):
        self.put("a.py", "\n".join([
            f'password="{PASSWORD}"',
            f"client_secret: '{PASSWORD}'",
            f'{{"api_key": "{PASSWORD}"}}',
            f'SECRET_KEY = "{PASSWORD}"',
            f'token: str = "{PASSWORD}"',
        ]))
        self.assertEqual(self.evidence(), [f"a.py:{n} Zq9x****" for n in range(1, 6)])

    def test_ordinary_code_is_not_flagged(self):
        self.put("a.py", "\n".join([
            'password = os.environ["APP_PASSWORD"]',
            'if token == "":',
            'max_tokens = "100"',
            'secretary = "Sam"',
            'password = ""',
            "API_KEY=your-api-key-here",
        ]))
        self.assertEqual(self.secrets(), [])

    def test_one_value_is_one_hit(self):
        self.put("a.py", f'token = "{GITHUB}"')
        self.assertEqual(self.evidence(), ["a.py:1 ghp_****"])

    def test_short_value_shows_no_characters(self):
        self.put("a.py", 'password = "q7!"')
        self.assertEqual(self.evidence(), ["a.py:1 ****"])

    def test_full_values_never_appear_in_any_output(self):
        self.put("app.py", "\n".join(f'secret = "{value}"' for value in FULL_VALUES))
        for flags in ((), ("--full",), ("--json",), ("--note",)):
            with self.subTest(flags=flags):
                proc = subprocess.run(
                    [sys.executable, os.fspath(SCRIPT), os.fspath(self.root), *flags],
                    capture_output=True,
                    encoding="utf-8",
                    env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertIn("Possible secret in code", proc.stdout)
                for value in FULL_VALUES:
                    self.assertNotIn(value, proc.stdout + proc.stderr)

    def test_skipped_places(self):
        line = f'password = "{PASSWORD}"'
        for relative in (
            ".git/config",
            "node_modules/pkg/a.js",
            "__pycache__/a.py",
            "docs/guide.md",
            "pkg/Docs/guide.md",
            "tests/test_a.py",
            ".env",
        ):
            self.put(relative, line)
        self.put("binary.bin", "\0" + line)
        self.put("large.txt", line + "\n" + "x" * ONE_MIB)
        self.assertEqual(self.secrets(), [])

    def test_utf16_file_is_read(self):
        self.put("settings.ps1", f'$password = "{PASSWORD}"', encoding="utf-16")
        self.assertEqual(self.evidence(), ["settings.ps1:1 Zq9x****"])

    def test_file_that_cannot_be_opened_is_listed(self):
        self.put("a.py", "x = 1")
        found = collect(self.root)
        with patch("secret_guard.read_bytes", side_effect=PermissionError(13, "denied")):
            review(found)
        self.assertEqual(
            [(p.relative.as_posix(), p.operation, p.reason) for p in found.problems],
            [("a.py", "read contents", "permission denied")],
        )

    def test_the_tool_does_not_flag_its_own_source(self):
        found = review(collect(REPO_ROOT))
        flagged = [hit.relative for hit in found.secrets if len(hit.relative.parts) == 1]
        self.assertEqual(flagged, [])

    def test_demo_folder_is_blocked(self):
        found = review(collect(REPO_ROOT / "demo" / "leaky-app"))
        ranked = rank(found)
        self.assertEqual(verdict(ranked), "BLOCK")
        self.assertIn(TITLE, [item["title"] for item in ranked])
        proc = subprocess.run(
            [sys.executable, os.fspath(SCRIPT), "demo/leaky-app", "--json"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        data = json.loads(proc.stdout)
        self.assertEqual((data["verdict"], data["simulated"]), ("BLOCK", True))


if __name__ == "__main__":
    unittest.main()
