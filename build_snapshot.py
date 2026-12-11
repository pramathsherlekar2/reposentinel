"""Save scan results for the hosted demo, which cannot run the scanner.

Run `python build_snapshot.py` after changing the scanner, samples or demo.
"""

import json
import sys

# Leave no cache files next to the scanned samples.
sys.dont_write_bytecode = True

from checks import review
from dashboard import ALLOWED_FOLDERS, DASHBOARD_DIR, PROJECT_ROOT
from inventory import collect
from note import note_text
from repocheck import json_report


SNAPSHOT_DIR = DASHBOARD_DIR / "snapshot"


def snapshot_files():
    """Return {file name: text} for every folder the dashboard offers."""
    files = {}
    for name, folder in ALLOWED_FOLDERS.items():
        root = (PROJECT_ROOT / folder).resolve()
        report = json_report(root, review(collect(root)))
        # The page uses this to say the results are saved, not live.
        report["snapshot"] = True
        files[f"{name}.json"] = json.dumps(report, indent=2) + "\n"
        files[f"{name}.md"] = note_text(report) + "\n"
    return files


def main():
    SNAPSHOT_DIR.mkdir(exist_ok=True)
    for file_name, text in snapshot_files().items():
        (SNAPSHOT_DIR / file_name).write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote dashboard/snapshot/{file_name}")


if __name__ == "__main__":
    main()
