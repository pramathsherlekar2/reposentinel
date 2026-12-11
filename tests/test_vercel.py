import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import urlopen

import dashboard
from checks import review
from inventory import collect
from note import note_text
from repocheck import json_report


REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_handler(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.handler


SCAN_HANDLER = _load_handler(REPO_ROOT / "api" / "scan.py")
NOTE_HANDLER = _load_handler(REPO_ROOT / "api" / "note.py")


class _QuietScanHandler(SCAN_HANDLER):
    def log_message(self, format, *args):
        pass


class _QuietNoteHandler(NOTE_HANDLER):
    def log_message(self, format, *args):
        pass


class VercelEndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scan_server = ThreadingHTTPServer(("127.0.0.1", 0), _QuietScanHandler)
        cls.scan_url = f"http://127.0.0.1:{cls.scan_server.server_address[1]}"
        cls.scan_thread = threading.Thread(
            target=cls.scan_server.serve_forever, daemon=True
        )
        cls.scan_thread.start()

        cls.note_server = ThreadingHTTPServer(("127.0.0.1", 0), _QuietNoteHandler)
        cls.note_url = f"http://127.0.0.1:{cls.note_server.server_address[1]}"
        cls.note_thread = threading.Thread(
            target=cls.note_server.serve_forever, daemon=True
        )
        cls.note_thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.scan_server.shutdown()
        cls.scan_server.server_close()
        cls.scan_thread.join(timeout=5)
        cls.note_server.shutdown()
        cls.note_server.server_close()
        cls.note_thread.join(timeout=5)

    def get_error(self, url):
        with self.assertRaises(HTTPError) as ctx:
            urlopen(url)
        with ctx.exception as err:
            return err.code, err.headers.get("Content-Type"), json.loads(err.read().decode("utf-8"))

    def test_handlers_inherit_base_http_request_handler(self):
        self.assertTrue(issubclass(SCAN_HANDLER, BaseHTTPRequestHandler))
        self.assertTrue(issubclass(NOTE_HANDLER, BaseHTTPRequestHandler))
        self.assertFalse((REPO_ROOT / "api" / "_common.py").exists())
        self.assertTrue((REPO_ROOT / "vercel_common.py").is_file())

    def test_entrypoints_import_from_outside_project_root(self):
        with tempfile.TemporaryDirectory() as other_dir:
            for endpoint in ("scan.py", "note.py"):
                with self.subTest(endpoint=endpoint):
                    target = REPO_ROOT / "api" / endpoint
                    code = (
                        "import importlib.util, sys; "
                        f"sys.path = [p for p in sys.path if p not in ({str(REPO_ROOT)!r}, '')]; "
                        f"spec = importlib.util.spec_from_file_location('vc_entry', {str(target)!r}); "
                        "mod = importlib.util.module_from_spec(spec); "
                        "spec.loader.exec_module(mod); "
                        "assert hasattr(mod, 'handler')"
                    )
                    proc = subprocess.run(
                        [sys.executable, "-B", "-c", code],
                        cwd=other_dir,
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_scan_endpoint_for_all_allowed_folders(self):
        with patch("subprocess.run", side_effect=AssertionError("git must not run")):
            for name, relative in dashboard.ALLOWED_FOLDERS.items():
                with self.subTest(folder=name):
                    with urlopen(f"{self.scan_url}/api/scan?folder={name}") as response:
                        self.assertEqual(response.status, 200)
                        self.assertEqual(response.headers.get("Content-Type"), "application/json")
                        actual = json.loads(response.read().decode("utf-8"))

                    root = (REPO_ROOT / relative).resolve()
                    expected = json_report(root, review(collect(root)))
                    self.assertEqual(actual, expected)

    def test_note_endpoint_for_all_allowed_folders(self):
        with patch("subprocess.run", side_effect=AssertionError("git must not run")):
            for name, relative in dashboard.ALLOWED_FOLDERS.items():
                with self.subTest(folder=name):
                    with urlopen(f"{self.note_url}/api/note?folder={name}") as response:
                        self.assertEqual(response.status, 200)
                        self.assertEqual(
                            response.headers.get("Content-Type"),
                            "text/markdown; charset=utf-8",
                        )
                        self.assertEqual(
                            response.headers.get("Content-Disposition"),
                            f'attachment; filename="reposentinel-{name}.md"',
                        )
                        actual = response.read().decode("utf-8")

                    root = (REPO_ROOT / relative).resolve()
                    expected = note_text(json_report(root, review(collect(root))))
                    self.assertEqual(actual, expected)

    def test_unknown_folders_return_400(self):
        for base in (self.scan_url, self.note_url):
            for query in ("", "?folder=unknown", "?folder=../good", "?folder=good&folder=bad"):
                with self.subTest(base=base, query=query):
                    self.assertEqual(
                        self.get_error(f"{base}/{query}"),
                        (400, "application/json", {"error": "Unknown folder"}),
                    )

    def test_unexpected_exception_returns_500_json(self):
        with patch("vercel_common.collect", side_effect=RuntimeError("boom")):
            for url in (f"{self.scan_url}/api/scan?folder=bad", f"{self.note_url}/api/note?folder=bad"):
                with self.subTest(url=url):
                    status, content_type, payload = self.get_error(url)
                    self.assertEqual(status, 500)
                    self.assertEqual(content_type, "application/json")
                    self.assertIn("boom", payload["error"])

    def test_vercel_json_config(self):
        config = json.loads((REPO_ROOT / "vercel.json").read_text(encoding="utf-8"))
        self.assertEqual(
            config["functions"],
            {"api/*.py": {"includeFiles": "{*.py,samples/**,demo/**,docs/**}"}},
        )
        rewrites = [(item["source"], item["destination"]) for item in config["rewrites"]]
        self.assertIn(("/scan", "/api/scan"), rewrites)
        self.assertIn(("/note", "/api/note"), rewrites)
        self.assertIn(("/", "/dashboard/index.html"), rewrites)
        self.assertIn(("/(.*)", "/dashboard/$1"), rewrites)

    def test_hosted_banner_present_and_hidden_by_default(self):
        html = (REPO_ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
        plain = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html))
        self.assertIn(
            "Live demo on bundled sample folders only. Run python dashboard.py locally to scan your own project.",
            plain,
        )
        self.assertIn('id="hosted-banner" class="hosted-banner hidden"', html)

        script = (REPO_ROOT / "dashboard" / "app.js").read_text(encoding="utf-8")
        self.assertIn("hosted-banner", script)


if __name__ == "__main__":
    unittest.main()
