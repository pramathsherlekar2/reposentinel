"""Shared helpers for Vercel serverless endpoints."""

import json
import sys
from pathlib import Path
from urllib.parse import parse_qs

sys.dont_write_bytecode = True

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from checks import review
from dashboard import ALLOWED_FOLDERS
from inventory import collect
from repocheck import ScanError, folder_arg, json_report


def send_json(handler, status, payload):
    body = json.dumps(payload, indent=2).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def run_allowed_scan(handler, query):
    """Validate ?folder=NAME and return (name, report_dict), or send error and return None."""
    params = parse_qs(query, keep_blank_values=True)
    values = params.get("folder", [])
    if len(values) != 1 or values[0] not in ALLOWED_FOLDERS:
        send_json(handler, 400, {"error": "Unknown folder"})
        return None

    name = values[0]
    target = PROJECT_ROOT / ALLOWED_FOLDERS[name]
    try:
        root = folder_arg(target)
        inventory = collect(root)
        results = review(inventory)
        return name, json_report(root, results)
    except ScanError as exc:
        send_json(handler, 500, {"error": str(exc)[:160]})
        return None
    except OSError as exc:
        reason = exc.strerror or type(exc).__name__
        send_json(handler, 500, {"error": f"Could not scan {target}: {reason}"[:160]})
        return None
    except Exception as exc:
        send_json(handler, 500, {"error": f"{type(exc).__name__}: {exc}"[:160]})
        return None
