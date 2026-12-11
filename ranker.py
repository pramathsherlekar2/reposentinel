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


ENV_GUIDE_STEP = "See docs/ENV_GUIDE.md for a safe .env example."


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
                    "Change every key or password in the file; Git history still holds them.",
                    "Run git rm --cached on the file, which keeps your local copy.",
                    "Make sure .env is listed in .gitignore, then commit.",
                    ENV_GUIDE_STEP,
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
                        "Create a .gitignore file at the repository root.",
                        "Add a line that says .env to it.",
                        "Check that git status no longer lists the file before committing.",
                        ENV_GUIDE_STEP,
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
                    "Rotate the key or password, and treat the old one as exposed.",
                    "Replace it in the code with a value read from an environment variable.",
                    "Commit the change; remember Git history still holds the old value.",
                    ENV_GUIDE_STEP,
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
                    "Check whether the project needs this file.",
                    "If not, delete it or list it in .gitignore.",
                    "If it is already committed, run git rm --cached on it and commit.",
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
                    "Open each listed entry yourself and check its permissions.",
                    "Fix the access, then run the scan again.",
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
                    "Create README.md at the repository root.",
                    "Say what the project does.",
                    "List the commands to install and run it.",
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
                    "Create .gitignore at the repository root.",
                    "List secret files such as .env.",
                    "List build output and dependency folders such as node_modules/.",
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
                    "Ask the owner which licence applies.",
                    "Add a LICENSE file with that licence's text at the repository root.",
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
                    "Ask the author how this change was checked.",
                    "Ask for tests that cover the main behaviour.",
                    "Run those tests before merging.",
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
                    "Find where the link points.",
                    "Check that content by hand, because the scan did not follow it.",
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
                    "Open the listed files and confirm whether they should be empty.",
                    "Delete the ones that are not needed.",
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
