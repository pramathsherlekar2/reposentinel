import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from checks import ONE_MIB, review
from git_files import committed_env
from inventory import collect
from render import group, report_text


SCRIPT = Path(__file__).resolve().parents[1] / "repocheck.py"


class FolderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = (Path(self.temp.name) / "first review").resolve()
        self.root.mkdir()

    def put(self, relative, data=b"notes"):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def results(self):
        return review(collect(self.root))

    def test_readme_variants(self):
        self.put("Readme.rst")
        self.assertEqual(self.results().root_checks.readme, Path("Readme.rst"))

    def test_nested_readme_does_not_count(self):
        self.put("docs/README.md")
        self.assertIsNone(self.results().root_checks.readme)

    def test_empty_file_is_listed(self):
        self.put("empty.txt", b"")
        self.assertEqual(self.results().size_checks.empty[0].relative, Path("empty.txt"))

    def test_empty_folder(self):
        sizes = self.results().size_checks
        self.assertEqual(sizes.regular_count, 0)
        self.assertEqual(sizes.largest, 0)

    def test_lowercase_licence(self):
        self.put("licence")
        self.assertEqual(self.results().root_checks.license, Path("licence"))

    def test_license_variants(self):
        for name in ("license.md", "LICENSE.txt", "Licence", "COPYING"):
            with self.subTest(name=name):
                path = self.put(name)
                self.assertEqual(self.results().root_checks.license, Path(name))
                path.unlink()

    def test_folders_are_not_counted_as_files(self):
        self.put("local/notes.txt", b"abc")
        report = report_text(self.results())
        self.assertNotIn("Entries checked", report)
        self.assertRegex(report, r"Largest file +3 bytes")

    def test_size_section_with_file_and_subfolder(self):
        self.put("notes.txt", b"abc")
        (self.root / "docs").mkdir()
        inventory = collect(self.root)
        # Folder sizes vary by system, so give this one a size over the limit.
        inventory.entries = [
            replace(item, length=ONE_MIB + 1) if item.directory else item
            for item in inventory.entries
        ]
        findings = review(inventory)
        self.assertEqual(findings.size_checks.over_limit, [])
        self.assertRegex(report_text(findings), r"Files checked +1\b")

    def check_link_is_reported(self):
        report = report_text(self.results())
        self.assertRegex(report, r"Not scanned: link +again\b")
        self.assertNotIn("again/record.txt", report)
        self.assertEqual(len(collect(self.root).files), 1)

    def test_symlinked_folder_is_reported(self):
        self.put("archive/record.txt")
        try:
            (self.root / "again").symlink_to("archive", target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"cannot create a symlink here: {exc}")
        self.check_link_is_reported()

    @unittest.skipUnless(os.name == "nt", "junctions are a Windows feature")
    def test_junction_is_reported(self):
        import _winapi

        self.put("archive/record.txt")
        _winapi.CreateJunction(str(self.root / "archive"), str(self.root / "again"))
        self.addCleanup(os.rmdir, self.root / "again")
        self.check_link_is_reported()

    def test_unprintable_in_console_encoding(self):
        self.put("\u65e5\u672c.txt", b"")
        proc = subprocess.run(
            [sys.executable, os.fspath(SCRIPT), os.fspath(self.root)],
            capture_output=True,
            env={**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"},
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn(b"\\u65e5\\u672c.txt", proc.stdout)

    def commit_all(self):
        if shutil.which("git") is None:
            self.skipTest("Git is not available")
        for args in (
            ["init", "-q"],
            ["add", "-f", "."],
            ["-c", "user.name=Neel", "-c", "user.email=neel@example.invalid",
             "commit", "-qm", "start"],
        ):
            subprocess.run(["git", "-C", os.fspath(self.root), *args], check=True)

    def test_committed_env_in_skipped_folder_is_not_absent(self):
        self.put("node_modules/pkg/.env")
        self.commit_all()
        env = self.results().env_checks
        self.assertEqual(env.committed_only, [])
        self.assertEqual(env.both, [Path("node_modules/pkg/.env")])

    def test_subfolder_of_checkout_message(self):
        self.put("docs/notes.txt")
        self.commit_all()
        note = committed_env(self.root / "docs").note
        self.assertIn("Not the top of a Git checkout", note)

    def test_strict_size_cutoff(self):
        self.put("docs/equal.bin", b"x" * ONE_MIB)
        self.put("docs/over.bin", b"x" * (ONE_MIB + 1))
        self.assertEqual(
            [item.relative for item in self.results().size_checks.over_limit],
            [Path("docs/over.bin")],
        )

    def test_env_in_archive(self):
        self.put("local/.env", b"REPORT_PORT=8184")
        findings = self.results()
        self.assertEqual(findings.env_checks.on_disk_only, [Path("local/.env")])
        self.assertNotIn("REPORT_PORT", report_text(findings))

    def test_git_head_is_used_when_available(self):
        self.put(".env")
        if shutil.which("git") is None:
            self.assertFalse(committed_env(self.root).available)
            return
        for args in (
            ["init", "-q"],
            ["add", ".env"],
            ["-c", "user.name=Neel", "-c", "user.email=neel@example.invalid",
             "commit", "-qm", "start"],
        ):
            subprocess.run(["git", "-C", os.fspath(self.root), *args], check=True)
        self.assertEqual(committed_env(self.root).env_paths, (Path(".env"),))

    def test_list_modes(self):
        numbers = list(range(12))
        self.assertIn("and 2 more", group("Items", numbers, str, False)[-1])
        self.assertEqual(group("Items", numbers, str, True)[-1], "    11")

    def test_scan_from_another_folder(self):
        self.put("README.md")
        proc = subprocess.run(
            [sys.executable, os.fspath(SCRIPT), os.fspath(self.root)],
            cwd=self.root.parent,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Repo health for first review", proc.stdout)

    @unittest.skip("I need a machine where I can create the link first")
    def test_link_back_into_same_project(self):
        self.put("archive/record.txt")
        (self.root / "again").symlink_to("archive", target_is_directory=True)
        self.assertEqual(len(collect(self.root).files), 1)


if __name__ == "__main__":
    unittest.main()
