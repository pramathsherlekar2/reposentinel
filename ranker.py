EMPTY_NOTE = "This folder is empty, so there is nothing to review."


def is_empty(findings):
    """True when there are no files and nothing was left unscanned."""
    inventory = findings.inventory
    return not (
        inventory.files
        or inventory.ignored_folders
        or inventory.skipped_links
        or inventory.skipped_special
        or inventory.problems
        or findings.env_checks.revision.env_paths
    )


DONE_STEP = "Done when: re-run RepoSentinel and this finding is gone."


def _finding(title, severity, score, evidence, advice, steps):
    return {
        "rank": 0,
        "title": title,
        "severity": severity,
        "score": score,
        "evidence": evidence,
        "advice": advice,
        "steps": steps,
    }


def _empty_evidence(empty_items):
    count = len(empty_items)
    noun = "file" if count == 1 else "files"
    preview = ", ".join(item.relative.as_posix() for item in empty_items[:3])
    if count > 3:
        return f"{count} empty {noun} (first 3: {preview})"
    return f"{count} empty {noun}: {preview}"


def _problem_evidence(problems):
    count = len(problems)
    noun = "entry" if count == 1 else "entries"
    preview = ", ".join(problem.relative.as_posix() for problem in problems[:3])
    return f"{count} unreadable {noun}: {preview}"


def rank(findings):
    """Prioritize repository findings from review() into ranked dicts."""
    items = []
    env = findings.env_checks
    root = findings.root_checks
    sizes = findings.size_checks
    inventory = findings.inventory

    for path in (*env.both, *env.committed_only):
        items.append(
            _finding(
                ".env file tracked in Git",
                "critical",
                10,
                path.as_posix(),
                "Remove it from Git (git rm --cached) and rotate its keys",
                [
                    f"Run: git rm --cached {path.as_posix()}  (Git stops tracking it; the file stays on your disk)",
                    "Add .env to .gitignore at the repository root so Git ignores it going forward.",
                    "Run: git status  - the .env file should no longer be listed as tracked.",
                    "If it held real keys, change them now - old values stay in Git history. See docs/ENV_GUIDE.md.",
                    DONE_STEP,
                ],
            )
        )

    if root.gitignore is None:
        for path in env.on_disk_only:
            items.append(
                _finding(
                    ".env file present without .gitignore",
                    "high",
                    7,
                    path.as_posix(),
                    "Add .env to .gitignore before committing",
                    [
                        "Create .gitignore at the repository root and add the line: .env",
                        "Run: git rm --cached <path to .env>  (Git stops tracking it; the file stays on your disk)",
                        "Run: git status  - the .env file should no longer be listed",
                        "If it held real keys, change them now - old values stay in Git history. See docs/ENV_GUIDE.md.",
                        DONE_STEP,
                    ],
                )
            )

    for hit in findings.secrets:
        items.append(
            _finding(
                "Possible secret in code",
                "critical",
                10,
                f"{hit.relative.as_posix()}:{hit.line} {hit.preview}",
                "Remove it from the code, load it from an environment variable, and rotate it",
                [
                    "Revoke or rotate the key at its provider right away (e.g. GitHub > Settings > Developer settings > Tokens).",
                    'Move the value into .env and read it in code with os.environ["NAME"].',
                    "Add .env to .gitignore and commit .env.example with the key name only. See docs/ENV_GUIDE.md.",
                    DONE_STEP,
                ],
            )
        )

    for entry in sizes.over_limit:
        items.append(
            _finding(
                "File over 1 MiB",
                "high",
                6,
                entry.relative.as_posix(),
                "Move it out of the repo or add it to .gitignore",
                [
                    "Check if the file is really needed in the repository.",
                    "If not, remove it and add its name to .gitignore; if yes, use Git LFS or a release download.",
                    DONE_STEP,
                ],
            )
        )

    if inventory.problems:
        items.append(
            _finding(
                "Unreadable entries during scan",
                "medium",
                3,
                _problem_evidence(inventory.problems),
                "Check these files by hand; they could not be read",
                [
                    "Check permissions on each listed path (e.g. ls -l <path> on macOS/Linux or Properties > Security on Windows).",
                    "Grant read access to the folder or file, or move unreadable files out of the repository.",
                    DONE_STEP,
                ],
            )
        )

    if root.readme is None:
        items.append(
            _finding(
                "Missing README",
                "medium",
                4,
                "No README found at repository root",
                "Add a README that says what the project does and how to run it",
                [
                    "Preview a template: py repocheck.py <folder copy> --fix readme",
                    "Fill in: what the project does, how to install, how to run, one example.",
                    "Commit README.md yourself after reviewing it.",
                    DONE_STEP,
                ],
            )
        )

    if root.gitignore is None:
        items.append(
            _finding(
                "Missing .gitignore",
                "medium",
                4,
                "No .gitignore found at repository root",
                "Add a .gitignore for secrets and build files",
                [
                    "Preview: py repocheck.py <folder copy> --fix gitignore",
                    "Make sure it lists .env, __pycache__/, node_modules/ and *.log",
                    DONE_STEP,
                ],
            )
        )

    if root.license is None:
        items.append(
            _finding(
                "Missing LICENSE",
                "low",
                2,
                "No LICENSE or LICENSE.md found at repository root",
                "Add a LICENSE so others know how they can use the code",
                [
                    "Ask the owner which licence to use (MIT is common for student projects).",
                    "Copy that licence's full text from choosealicense.com into a file named LICENSE at the root.",
                    'Commit it: git add LICENSE then git commit -m "Add licence"',
                    DONE_STEP,
                ],
            )
        )

    if not findings.has_tests:
        items.append(
            _finding(
                "No tests found",
                "low",
                2,
                f"No tests/ folder or test_*.py files in {inventory.root.name}",
                "Ask the author how this code is checked before merging.",
                [
                    "Ask the author how the change was checked.",
                    "Request at least one test for the main feature in a tests/ folder (e.g. tests/test_main.py).",
                    "Run: python -m unittest discover -s tests - merge only if they pass.",
                    DONE_STEP,
                ],
            )
        )

    for path in inventory.skipped_links:
        items.append(
            _finding(
                "Skipped symlink or mapped folder",
                "low",
                2,
                path.as_posix(),
                "Check the linked folder by hand",
                [
                    "Inspect where the link points (e.g. ls -la <path> on macOS/Linux or dir /AL on Windows).",
                    "Check the target folder by hand, or replace the link with real files or a dependency entry.",
                    DONE_STEP,
                ],
            )
        )

    if sizes.empty:
        items.append(
            _finding(
                "Empty files",
                "low",
                1,
                _empty_evidence(sizes.empty),
                "Remove them or add content",
                [
                    "Open each listed file (or check git status) to see if it is unfinished or an intentional marker like __init__.py.",
                    "Delete unused empty files with git rm <file>, or add the missing content and commit.",
                    DONE_STEP,
                ],
            )
        )

    items.sort(key=lambda item: (-item["score"], item["title"]))
    for index, item in enumerate(items, start=1):
        item["rank"] = index
    return items


SEVERITIES = ("critical", "high", "medium", "low")


def at_or_above(ranked, level):
    """True if any finding is at least as severe as level."""
    wanted = SEVERITIES[: SEVERITIES.index(level) + 1]
    return any(item["severity"] in wanted for item in ranked)


def verdict(ranked):
    """The merge gate answer. It never says a change is safe to merge."""
    if at_or_above(ranked, "critical"):
        return "BLOCK"
    if at_or_above(ranked, "medium"):
        return "NEEDS REVIEW"
    return "READY FOR HUMAN REVIEW"


def health_score(ranked):
    """Compute a 0-100 health score from ranked findings."""
    total = sum(item["score"] for item in ranked)
    return max(0, 100 - 3 * total)


def summary_note(ranked):
    """Build a short plain-text summary from the top 3 findings' advice."""
    if not ranked:
        return "No problems found."

    advices = list(dict.fromkeys(item["advice"].rstrip(".") for item in ranked[:3]))
    if len(advices) == 1:
        return f"{advices[0]}."
    if len(advices) == 2:
        return f"{advices[0]}. Next: {advices[1]}."
    return f"{advices[0]}. Next: {advices[1]}; {advices[2]}."


def checks(findings):
    """Summarize root file presence and committed .env count."""
    root = findings.root_checks
    revision = findings.env_checks.revision
    return {
        "readme": "found" if root.readme is not None else "missing",
        "licence": "found" if root.license is not None else "missing",
        "gitignore": "found" if root.gitignore is not None else "missing",
        "tests": "found" if findings.has_tests else "missing",
        "env_tracked": len(revision.env_paths) if revision.available else 0,
    }
