import argparse
import json
import sys
from pathlib import Path

# I run this straight from project archives; leave their files alone.
sys.dont_write_bytecode = True

from checks import review
from fixer import FIX_KINDS, FixError, apply, describe_plan, plan_fix
from inventory import collect
from note import note_text
from ranker import (
    EMPTY_NOTE,
    SEVERITIES,
    at_or_above,
    checks,
    health_score,
    is_empty,
    rank,
    summary_note,
    verdict,
)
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
    output = parser.add_mutually_exclusive_group()
    output.add_argument(
        "--json",
        action="store_true",
        help="output the report as JSON",
    )
    output.add_argument(
        "--note",
        action="store_true",
        help="print a short Markdown note for a pull request comment",
    )
    output.add_argument(
        "--fix",
        choices=FIX_KINDS,
        help="show a small fix for the folder; nothing changes without --apply",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="make the change that --fix describes",
    )
    parser.add_argument(
        "--fail-on",
        choices=SEVERITIES,
        help="exit with code 1 if any finding is at or above this severity",
    )
    return parser


class ScanError(Exception):
    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


def folder_arg(path):
    try:
        root = path.resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        raise ScanError(f"Folder not found: {path}", 2) from None
    if not root.is_dir():
        raise ScanError(f"Not a folder: {path}", 2)
    return root


def not_scanned(inventory):
    items = [(problem.relative, problem.reason) for problem in inventory.problems]
    items += [(path, "link") for path in inventory.skipped_links]
    return [{"path": path.as_posix(), "reason": reason} for path, reason in sorted(items)]


def json_report(root, results):
    repo_dir = Path(__file__).resolve().parent
    samples_dir = repo_dir / "samples"
    folder = (
        root.relative_to(repo_dir).as_posix()
        if root != repo_dir and root.is_relative_to(repo_dir)
        else root.as_posix()
    )
    simulated = any(
        root != bundled and root.is_relative_to(bundled)
        for bundled in (samples_dir, repo_dir / "demo")
    )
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
        "verdict": verdict(ranked),
        "folder": folder,
        "simulated": simulated,
        "health_score": health_score(ranked),
        "files_scanned": results.size_checks.regular_count,
        "folders_opened": results.inventory.folders_read,
        "checks": check_status,
        "findings": ranked,
        "passed": passed,
        "not_scanned": not_scanned(results.inventory),
        "summary_note": EMPTY_NOTE if is_empty(results) else summary_note(ranked),
        "not_checked": [
            "Code logic",
            "Security of the code itself",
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
    if args.apply and not args.fix:
        parser.error("--apply only works with --fix")
    if args.fix and (args.fail_on or args.full):
        parser.error("--fix cannot be combined with --fail-on or --full")
    try:
        return fix(args) if args.fix else scan(args)
    except ScanError as exc:
        message, code = str(exc), exc.code
    except BrokenPipeError:
        return 1
    except Exception as exc:
        # Last resort, so nobody is shown a traceback.
        message, code = f"Unexpected error: {type(exc).__name__}: {exc}", 1
    if args.json:
        print(json.dumps({"error": message}))
    else:
        print(message, file=sys.stderr)
    return code


def fix(args):
    root = folder_arg(args.folder)
    try:
        plan = plan_fix(root, args.fix)
        if args.apply and plan is not None:
            apply(plan)
    except FixError as exc:
        raise ScanError(str(exc), 1) from None
    print(describe_plan(plan, applied=args.apply))
    return 0


def scan(args):
    root = folder_arg(args.folder)
    try:
        inventory = collect(root)
    except OSError as exc:
        reason = exc.strerror or type(exc).__name__
        raise ScanError(f"Could not scan {root}: {reason}", 1) from None

    results = review(inventory)
    if args.json:
        print(json.dumps(json_report(root, results), indent=2))
    elif args.note:
        print(note_text(json_report(root, results)))
    else:
        print(report_text(results, full=args.full))
    failed = args.fail_on is not None and at_or_above(rank(results), args.fail_on)
    return 1 if inventory.problems or failed else 0


if __name__ == "__main__":
    sys.exit(main())
