import sys, os; sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.dont_write_bytecode = True

from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit

from note import note_text
from vercel_common import run_allowed_scan, send_json


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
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
        except Exception as exc:
            send_json(self, 500, {"error": f"{type(exc).__name__}: {exc}"[:160]})
