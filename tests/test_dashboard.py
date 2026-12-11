import json
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import urlopen

import dashboard
from fixer import FIX_KINDS, plan_fix


class _QuietHandler(dashboard.DashboardHandler):
    def log_message(self, format, *args):
        pass


class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _QuietHandler)
        cls.port = cls.server.server_address[1]
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def test_binds_localhost_8000(self):
        self.assertEqual(dashboard.HOST, "127.0.0.1")
        self.assertEqual(dashboard.PORT, 8000)

    def test_serves_dashboard_index(self):
        with urlopen(f"{self.base_url}/") as response:
            self.assertEqual(response.status, 200)
            body = response.read().decode("utf-8")
        self.assertIn("RepoSentinel", body)

    def test_allowed_folder_returns_json_with_health_score(self):
        for name in ("good", "bad"):
            with self.subTest(folder=name):
                with urlopen(f"{self.base_url}/scan?folder={name}") as response:
                    self.assertEqual(response.status, 200)
                    self.assertEqual(response.headers.get("Content-Type"), "application/json")
                    payload = json.loads(response.read().decode("utf-8"))
                self.assertIn("health_score", payload)
                self.assertIsInstance(payload["health_score"], int)
                self.assertEqual(payload["folder"], f"samples/{name}")

    def test_demo_folder_is_scanned_and_blocked(self):
        with urlopen(f"{self.base_url}/scan?folder=demo") as response:
            self.assertEqual(response.status, 200)
            payload = json.loads(response.read().decode("utf-8"))
        self.assertEqual(payload["folder"], "demo/leaky-app")
        self.assertEqual(payload["verdict"], "BLOCK")

    def get(self, path):
        with urlopen(f"{self.base_url}{path}") as response:
            return response.headers, response.read().decode("utf-8")

    def get_error(self, path):
        with self.assertRaises(HTTPError) as ctx:
            urlopen(f"{self.base_url}{path}")
        with ctx.exception as err:
            return err.code, json.loads(err.read().decode("utf-8"))

    def test_note_downloads_markdown_for_each_folder(self):
        for name in dashboard.ALLOWED_FOLDERS:
            with self.subTest(folder=name):
                headers, body = self.get(f"/note?folder={name}")
                self.assertEqual(headers.get("Content-Type"), "text/markdown; charset=utf-8")
                self.assertEqual(
                    headers.get("Content-Disposition"),
                    f'attachment; filename="reposentinel-{name}.md"',
                )
                self.assertTrue(body.startswith("Verdict: "))
                self.assertIn("## RepoSentinel review note", body)

    def test_note_uses_the_same_allowlist(self):
        for query in ("", "?folder=unknown", "?folder=../good", "?folder=good&folder=bad"):
            with self.subTest(query=query):
                self.assertEqual(
                    self.get_error(f"/note{query}"), (400, {"error": "Unknown folder"})
                )

    def test_note_reports_scanner_failure(self):
        failed = subprocess.CompletedProcess([], 1, stdout="", stderr="Could not scan folder")
        with patch("dashboard.subprocess.run", return_value=failed):
            self.assertEqual(
                self.get_error("/note?folder=good"), (500, {"error": "Could not scan folder"})
            )

    def test_report_with_unread_entries_is_still_served(self):
        partial = subprocess.CompletedProcess([], 1, stdout='{"health_score": 91}', stderr="")
        with patch("dashboard.subprocess.run", return_value=partial):
            _, body = self.get("/scan?folder=good")
        self.assertEqual(json.loads(body), {"health_score": 91})

    def test_scanner_error_message_is_passed_on(self):
        failed = subprocess.CompletedProcess(
            [], 2, stdout="", stderr="Folder not found: samples/good"
        )
        with patch("dashboard.subprocess.run", return_value=failed):
            self.assertEqual(
                self.get_error("/scan?folder=good"),
                (500, {"error": "Folder not found: samples/good"}),
            )
        as_json = subprocess.CompletedProcess(
            [], 1, stdout='{"error": "Could not scan folder"}', stderr=""
        )
        with patch("dashboard.subprocess.run", return_value=as_json):
            self.assertEqual(
                self.get_error("/scan?folder=good"), (500, {"error": "Could not scan folder"})
            )

    def test_page_only_offers_fixes_that_exist(self):
        script = (dashboard.DASHBOARD_DIR / "app.js").read_text(encoding="utf-8")
        used = set()
        for group in re.findall(r"kinds: \[([^\]]*)\]", script):
            used.update(re.findall(r'"([^"]+)"', group))
        self.assertEqual(used, set(FIX_KINDS))
        self.assertNotIn("innerHTML", script)

    def test_fixer_accepts_a_copy_under_work(self):
        work = dashboard.PROJECT_ROOT / "work"
        created = not work.exists()
        work.mkdir(exist_ok=True)
        if created:
            self.addCleanup(lambda: work.rmdir() if not any(work.iterdir()) else None)
        with tempfile.TemporaryDirectory(dir=work) as temp:
            copy = Path(temp) / "bad"
            shutil.copytree(dashboard.PROJECT_ROOT / "samples" / "bad", copy)
            for folder, kind in ((copy, "readme"), (copy, "gitignore"),
                                 (copy / "local", "env-example")):
                with self.subTest(kind=kind):
                    self.assertIsNotNone(plan_fix(folder.resolve(), kind))

    def test_work_folder_is_ignored_by_git(self):
        lines = (dashboard.PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8").split()
        self.assertIn("work/", lines)

    def test_unknown_folder_returns_400(self):
        for query in ("?folder=unknown", "?folder=../good", ""):
            with self.subTest(query=query):
                with self.assertRaises(HTTPError) as ctx:
                    urlopen(f"{self.base_url}/scan{query}")
                err = ctx.exception
                try:
                    self.assertEqual(err.code, 400)
                    self.assertEqual(err.headers.get("Content-Type"), "application/json")
                    payload = json.loads(err.read().decode("utf-8"))
                    self.assertEqual(payload, {"error": "Unknown folder"})
                finally:
                    err.close()

    def test_scanner_failure_returns_500(self):
        failed = subprocess.CompletedProcess(
            args=["repocheck.py"],
            returncode=1,
            stdout="",
            stderr="Could not scan folder",
        )
        with patch("dashboard.subprocess.run", return_value=failed):
            with self.assertRaises(HTTPError) as ctx:
                urlopen(f"{self.base_url}/scan?folder=good")
            err = ctx.exception
            try:
                self.assertEqual(err.code, 500)
                self.assertEqual(err.headers.get("Content-Type"), "application/json")
                payload = json.loads(err.read().decode("utf-8"))
                self.assertEqual(payload, {"error": "Could not scan folder"})
            finally:
                err.close()


if __name__ == "__main__":
    unittest.main()
