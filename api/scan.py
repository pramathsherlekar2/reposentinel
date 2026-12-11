import sys, os; sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.dont_write_bytecode = True

from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit

from vercel_common import run_allowed_scan, send_json


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            query = urlsplit(self.path).query
            scanned = run_allowed_scan(self, query)
            if scanned is None:
                return
            _, report = scanned
            send_json(self, 200, report)
        except Exception as exc:
            send_json(self, 500, {"error": f"{type(exc).__name__}: {exc}"[:160]})
