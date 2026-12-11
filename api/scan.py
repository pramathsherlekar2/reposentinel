"""Vercel serverless endpoint for /api/scan (rewritten from /scan)."""

import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit

_API_DIR = Path(__file__).resolve().parent
_ROOT_DIR = _API_DIR.parent
for _path in (str(_ROOT_DIR), str(_API_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from _common import run_allowed_scan, send_json


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        query = urlsplit(self.path).query
        scanned = run_allowed_scan(self, query)
        if scanned is None:
            return
        _, report = scanned
        send_json(self, 200, report)
