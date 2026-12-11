import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import inventory
import repocheck


SCRIPT = Path(__file__).resolve().parents[1] / "repocheck.py"
EMPTY_NOTE = "This folder is empty, so there is nothing to review."


class UnreadableEntry:
    """A directory entry whose details cannot be read."""

    def __init__(self, entry):
        self.name = entry.name
        self.path = entry.path

    def is_symlink(self):
        return False

    def stat(self, follow_symlinks=True):
        raise PermissionError(13, "Access is denied")


class BadFolderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def run_script(self, *args):
        proc = subprocess.run(
            [sys.executable, os.fspath(SCRIPT), *map(os.fspath, args)],
            capture_output=True,
            text=True,
        )
        self.assertNotIn("Traceback", proc.stderr)
        return proc

    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = repocheck.main([os.fspath(arg) for arg in args])
        return code, out.getvalue(), err.getvalue()

    def check_error(self, path, message):
        plain = self.run_script(path)
        self.assertEqual((plain.returncode, plain.stdout), (2, ""))
        self.assertEqual(plain.stderr.strip(), message)

        as_json = self.run_script(path, "--json")
        self.assertEqual((as_json.returncode, as_json.stderr), (2, ""))
        self.assertEqual(json.loads(as_json.stdout), {"error": message})

    def test_folder_does_not_exist(self):
        path = self.root / "nowhere"
        self.check_error(path, f"Folder not found: {path}")

    def test_path_is_a_file(self):
        path = self.root / "notes.txt"
        path.write_bytes(b"notes")
        self.check_error(path, f"Not a folder: {path}")

    def test_empty_folder(self):
        plain = self.run_script(self.root)
        self.assertEqual(plain.returncode, 0, plain.stderr)
        self.assertIn(EMPTY_NOTE, plain.stdout)
        self.assertRegex(plain.stdout, r"Files checked +0\b")

        data = json.loads(self.run_script(self.root, "--json").stdout)
        self.assertEqual(data["files_scanned"], 0)
        self.assertEqual(data["summary_note"], EMPTY_NOTE)

    def test_folder_with_a_file_is_not_called_empty(self):
        (self.root / "notes.txt").write_bytes(b"notes")
        self.assertNotIn(EMPTY_NOTE, self.run_script(self.root).stdout)

    def test_unreadable_folder_and_file_are_listed(self):
        (self.root / "locked").mkdir()
        (self.root / "secret.txt").write_bytes(b"x")
        (self.root / "open").mkdir()
        (self.root / "open" / "kept.txt").write_bytes(b"x")
        real_read_folder = inventory.read_folder

        def read_folder(folder):
            if folder.name == "locked":
                raise PermissionError(13, "Access is denied")
            return [
                UnreadableEntry(entry) if entry.name == "secret.txt" else entry
                for entry in real_read_folder(folder)
            ]

        with patch("inventory.read_folder", read_folder):
            code, text, err = self.run_main(self.root)
            json_code, output, _ = self.run_main(self.root, "--json")

        self.assertEqual((code, json_code, err), (1, 1, ""))
        self.assertRegex(text, r"Not scanned +2\b")
        self.assertIn("locked: permission denied", text)
        self.assertIn("secret.txt: permission denied", text)
        data = json.loads(output)
        self.assertEqual(data["files_scanned"], 1)
        self.assertEqual(
            data["not_scanned"],
            [
                {"path": "locked", "reason": "permission denied"},
                {"path": "secret.txt", "reason": "permission denied"},
            ],
        )
        self.assertNotEqual(data["summary_note"], EMPTY_NOTE)

    def test_unreadable_top_folder(self):
        with patch("inventory.read_folder", side_effect=PermissionError(13, "Access is denied")):
            code, out, err = self.run_main(self.root)
            self.assertEqual((code, out), (1, ""))
            self.assertIn("Could not scan", err)

            code, out, err = self.run_main(self.root, "--json")
            self.assertEqual((code, err), (1, ""))
            self.assertIn("Could not scan", json.loads(out)["error"])

    def test_unexpected_error_has_no_traceback(self):
        with patch("repocheck.review", side_effect=ValueError("boom")):
            code, out, err = self.run_main(self.root, "--json")
        self.assertEqual((code, err), (1, ""))
        self.assertEqual(json.loads(out), {"error": "Unexpected error: ValueError: boom"})


if __name__ == "__main__":
    unittest.main()
