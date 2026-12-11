import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "repocheck.py"
HIDDEN = "fake-value-123"


def run_script(*args):
    return subprocess.run(
        [sys.executable, "-B", os.fspath(SCRIPT), *map(os.fspath, args)],
        capture_output=True,
        encoding="utf-8",
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )


def snapshot(folder):
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in sorted(Path(folder).rglob("*"))
        if path.is_file()
    }


class FixTestCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base / "my project"
        self.root.mkdir()

    def put(self, name, data=b"x"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def fix(self, kind, apply=False):
        before = snapshot(self.root)
        proc = run_script(self.root, "--fix", kind, *(["--apply"] if apply else []))
        self.assertNotIn("Traceback", proc.stderr)
        if not apply or proc.returncode:
            self.assertEqual(snapshot(self.root), before, "nothing should change")
        return proc

    def assert_refused(self, kind, reason):
        for apply in (False, True):
            with self.subTest(kind=kind, apply=apply):
                proc = self.fix(kind, apply)
                self.assertEqual(proc.returncode, 1, proc.stdout)
                self.assertIn(reason, proc.stderr)


class ReadmeTests(FixTestCase):
    def test_dry_run_prints_exactly_what_apply_writes(self):
        self.put("app.py")
        self.put("src/inner.py")
        dry = self.fix("readme")
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertIn("Dry run", dry.stdout)

        self.assertEqual(self.fix("readme", apply=True).returncode, 0)
        written = (self.root / "README.md").read_text(encoding="utf-8")
        for text in ("# my project", "## What it does", "## How to run", "TODO", "`app.py`"):
            self.assertIn(text, written)
        self.assertNotIn("inner.py", written)
        for line in written.splitlines():
            self.assertIn(f"+ {line}".rstrip(), dry.stdout)

    def test_refused_when_any_readme_exists(self):
        self.put("Readme.rst")
        self.assert_refused("readme", "README already exists")


class GitignoreTests(FixTestCase):
    def test_creates_file(self):
        self.assertEqual(self.fix("gitignore", apply=True).returncode, 0)
        self.assertEqual((self.root / ".gitignore").read_bytes(), b".env\n")

    def test_appends_and_keeps_every_line(self):
        for before, after in (
            (b"*.log\nbuild/\n", b"*.log\nbuild/\n.env\n"),
            (b"*.log", b"*.log\n.env\n"),
            (b"*.log\r\n", b"*.log\r\n.env\r\n"),
            (b"# .env\n.env.local\n", b"# .env\n.env.local\n.env\n"),
        ):
            with self.subTest(before=before):
                self.put(".gitignore", before)
                self.assertEqual(self.fix("gitignore", apply=True).returncode, 0)
                self.assertEqual((self.root / ".gitignore").read_bytes(), after)

    def test_already_listed_changes_nothing(self):
        self.put(".gitignore", b"*.log\n.env\n")
        proc = self.fix("gitignore", apply=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("already", proc.stdout)
        self.assertEqual((self.root / ".gitignore").read_bytes(), b"*.log\n.env\n")

    def test_utf16_file_is_not_touched(self):
        self.put(".gitignore", "*.log\n".encode("utf-16"))
        self.assert_refused("gitignore", "not plain text")


class EnvExampleTests(FixTestCase):
    ENV = "\n".join([
        "# comment " + HIDDEN,
        "APP_NAME=" + HIDDEN,
        "export API_KEY = '" + HIDDEN + "'",
        'PRIVATE="first line',
        "abc" + HIDDEN.replace("-", "") + "=",
        'last line"',
        "-----BEGIN FAKE-----",
        "QUJD" + HIDDEN.replace("-", "") + "==",
        "-----END FAKE-----",
        "LONG=part \\",
        "tail" + HIDDEN.replace("-", "") + "=more",
        HIDDEN,
        "DEBUG=",
        "APP_NAME=again",
    ])

    def test_keys_only_and_no_value_is_ever_shown(self):
        self.put(".env", self.ENV.encode())
        dry = self.fix("env-example")
        applied = self.fix("env-example", apply=True)
        self.assertEqual((dry.returncode, applied.returncode), (0, 0), applied.stderr)
        written = (self.root / ".env.example").read_text(encoding="utf-8")
        self.assertEqual(written, "APP_NAME=\nAPI_KEY=\nPRIVATE=\nLONG=\nDEBUG=\n")
        for output in (dry.stdout, dry.stderr, applied.stdout, applied.stderr, written):
            self.assertNotIn(HIDDEN, output)
            self.assertNotIn(HIDDEN.replace("-", ""), output)

    def test_escaped_quote_does_not_end_a_value(self):
        word = HIDDEN.replace("-", "")
        self.put(".env", f'A="say \\"\n{word}=\nend"\nB=1\n'.encode())
        applied = self.fix("env-example", apply=True)
        self.assertEqual(applied.returncode, 0, applied.stderr)
        self.assertEqual((self.root / ".env.example").read_text(encoding="utf-8"), "A=\nB=\n")
        self.assertNotIn(word, applied.stdout)

    def test_refused_without_env(self):
        self.assert_refused("env-example", "no .env file")

    def test_refused_when_example_exists(self):
        self.put(".env", b"A=1")
        self.put(".env.example", b"KEEP=\n")
        self.assert_refused("env-example", ".env.example already exists")


class SafetyTests(FixTestCase):
    def test_shared_folders_are_refused(self):
        for folder in ("samples", "samples/bad", "demo", "demo/leaky-app"):
            before = snapshot(REPO_ROOT / folder)
            for kind in ("readme", "gitignore", "env-example"):
                with self.subTest(folder=folder, kind=kind):
                    proc = run_script(REPO_ROOT / folder, "--fix", kind, "--apply")
                    self.assertEqual(proc.returncode, 1)
                    self.assertIn("copy the folder", proc.stderr)
            self.assertEqual(snapshot(REPO_ROOT / folder), before)

    def test_linked_files_are_not_followed(self):
        outside = self.base / "outside.txt"
        outside.write_bytes(b"SECRET=1\n")
        try:
            (self.root / ".gitignore").symlink_to(outside)
            (self.root / ".env").symlink_to(outside)
        except OSError as exc:
            self.skipTest(f"cannot create a symlink here: {exc}")
        for kind in ("gitignore", "env-example"):
            proc = run_script(self.root, "--fix", kind, "--apply")
            self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertEqual(outside.read_bytes(), b"SECRET=1\n")
        self.assertFalse((self.root / ".env.example").exists())

    def test_hard_linked_gitignore_is_not_written(self):
        outside = self.base / "outside.txt"
        outside.write_bytes(b"keep\n")
        os.link(outside, self.root / ".gitignore")
        self.assert_refused("gitignore", "linked")
        self.assertEqual(outside.read_bytes(), b"keep\n")

    def test_bad_arguments(self):
        for args in (
            ("--apply",),
            ("--fix", "licence"),
            ("--fix", "readme", "--json"),
            ("--fix", "readme", "--fail-on", "low"),
        ):
            with self.subTest(args=args):
                self.assertEqual(run_script(self.root, *args).returncode, 2)


if __name__ == "__main__":
    unittest.main()
