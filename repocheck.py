import argparse
import json
import sys
from pathlib import Path

# I run this straight from project archives; leave their files alone.
sys.dont_write_bytecode = True

from checks import review
from inventory import collect
from ranker import checks, health_score, rank, summary_note
from render import report_text


def make_parser():
    parser = argparse.ArgumentParser(
        description="Look over a project folder before you open it.",
        epilog="Example: python repocheck.py samples/good",
    )
    parser.add_argument(
        "folder",
        type=Path,
        help="path to a folder or checked-out repository",
    )

    parser.add_argument(
        "--full",
        action="store_true",
        help="show the complete path lists in the report",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="output the report as JSON",
    )
    return parser


def folder_arg(parser, path):
    try:
        root = path.resolve(strict=True)
    except (OSError, RuntimeError):
        parser.error(f"cannot find folder {path}")
    if not root.is_dir():
        parser.error(f"expected a folder, got {path}")
    return root


def json_report(root, results):
    repo_dir = Path(__file__).resolve().parent
    samples_dir = repo_dir / "samples"
    folder = (
        root.relative_to(repo_dir).as_posix()
        if root != repo_dir and root.is_relative_to(repo_dir)
        else root.as_posix()
    )
    simulated = root != samples_dir and root.is_relative_to(samples_dir)
    ranked = rank(results)
    check_status = checks(results)
    passed = []
    if check_status["readme"] == "found":
        passed.append("README found")
    if check_status["licence"] == "found":
        passed.append("Licence found")
    if check_status["gitignore"] == "found":
        passed.append(".gitignore found")
    if check_status["tests"] == "found":
        passed.append("Tests found")

    return {
        "folder": folder,
        "simulated": simulated,
        "health_score": health_score(ranked),
        "files_scanned": results.size_checks.regular_count,
        "folders_opened": results.inventory.folders_read,
        "checks": check_status,
        "findings": ranked,
        "passed": passed,
        "summary_note": summary_note(ranked),
        "not_checked": [
            "Code quality",
            "Whether tests pass",
            "What .env files contain",
        ],
    }


def main(argv=None):
    # A redirected Windows console may not be able to print every filename.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    parser = make_parser()
    args = parser.parse_args(argv)
    root = folder_arg(parser, args.folder)
    try:
        inventory = collect(root)
    except OSError as exc:
        print(f"Could not scan {root}: {exc.strerror or type(exc).__name__}", file=sys.stderr)
        return 1

    results = review(inventory)
    try:
        if args.json:
            print(json.dumps(json_report(root, results), indent=2))
        else:
            print(report_text(results, full=args.full))
    except BrokenPipeError:
        return 1
    # TODO: maybe add a switch for use in a script.
    return 1 if inventory.problems else 0


if __name__ == "__main__":
    sys.exit(main())
