import json
import subprocess
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import urlopen

import dashboard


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
