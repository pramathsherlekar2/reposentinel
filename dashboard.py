import json
import os
import subprocess
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


HOST = "127.0.0.1"
PORT = 8000
# The only folders a request can scan: names map to fixed paths.
ALLOWED_FOLDERS = {
    "good": "samples/good",
    "bad": "samples/bad",
    "messy": "samples/messy",
    "demo": "demo/leaky-app",
}
PROJECT_ROOT = Path(__file__).resolve().parent
DASHBOARD_DIR = PROJECT_ROOT / "dashboard"
SCAN_TIMEOUT_SECONDS = 30


class DashboardHandler(SimpleHTTPRequestHandler):
    """Serve static dashboard assets and handle /scan API requests."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DASHBOARD_DIR), **kwargs)

    def _send_json_bytes(self, status, body):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self._send_json_bytes(status, body)

    def _run_scanner(self, query, flag):
        """Run repocheck on an allowed folder. Sends the error and returns None."""
        params = parse_qs(query, keep_blank_values=True)
        values = params.get("folder", [])
        if len(values) != 1 or values[0] not in ALLOWED_FOLDERS:
            self._send_json(400, {"error": "Unknown folder"})
            return None

        folder = ALLOWED_FOLDERS[values[0]]
        try:
            result = subprocess.run(
                [sys.executable, "repocheck.py", folder, flag],
                cwd=PROJECT_ROOT,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                env={**os.environ, "PYTHONIOENCODING": "utf-8:backslashreplace"},
                timeout=SCAN_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired:
            self._send_json(500, {"error": "Scanner timed out"})
            return None
        except OSError:
            self._send_json(500, {"error": "Could not start scanner"})
            return None

        # Exit 1 with a report means some entries could not be read; show it.
        if result.returncode == 0 or (result.returncode == 1 and result.stdout.strip()):
            return values[0], result.stdout

        lines = [line.strip() for line in result.stderr.splitlines() if line.strip()]
        message = lines[-1][:160] if lines else "Scanner failed"
        self._send_json(500, {"error": message})
        return None

    def _handle_scan(self, query):
        scanned = self._run_scanner(query, "--json")
        if scanned is None:
            return
        try:
            report = json.loads(scanned[1])
        except json.JSONDecodeError:
            self._send_json(500, {"error": "Invalid JSON from scanner"})
            return
        if "error" in report:
            self._send_json(500, {"error": str(report["error"])[:160]})
            return
        self._send_json_bytes(200, scanned[1].encode("utf-8"))

    def _handle_note(self, query):
        scanned = self._run_scanner(query, "--note")
        if scanned is None:
            return
        name, text = scanned
        body = text.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/markdown; charset=utf-8")
        # name is one of the allowlist keys, so it is safe inside the header.
        self.send_header(
            "Content-Disposition", f'attachment; filename="reposentinel-{name}.md"'
        )
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlsplit(self.path)
        if parsed.path == "/scan":
            self._handle_scan(parsed.query)
            return
        if parsed.path == "/note":
            self._handle_note(parsed.query)
            return
        super().do_GET()


def main():
    server = ThreadingHTTPServer((HOST, PORT), DashboardHandler)
    print(f"RepoSentinel dashboard: http://{HOST}:{PORT}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
