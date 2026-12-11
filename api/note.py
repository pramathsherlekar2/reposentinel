"""Vercel serverless endpoint for /api/note (rewritten from /note)."""

import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit

_API_DIR = Path(__file__).resolve().parent
_ROOT_DIR = _API_DIR.parent
for _path in (str(_ROOT_DIR), str(_API_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from _common import run_allowed_scan
from note import note_text


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        query = urlsplit(self.path).query
        scanned = run_allowed_scan(self, query)
        if scanned is None:
            return
        name, report = scanned
        body = note_text(report).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/markdown; charset=utf-8")
        self.send_header(
            "Content-Disposition", f'attachment; filename="reposentinel-{name}.md"'
        )
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
