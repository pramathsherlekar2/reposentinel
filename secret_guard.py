"""Look for secrets in small text files. Only a masked preview is ever kept."""

import codecs
import re
from dataclasses import dataclass
from pathlib import Path

from git_files import env_name
from inventory import ScanProblem, describe, path_order


SIZE_LIMIT = 1024 * 1024
# .git, node_modules and __pycache__ are already left out by the inventory.
SKIPPED_FOLDERS = frozenset({"docs", "tests"})

TOKEN_PATTERNS = (
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    # Not in the middle of a word, so "risk-..." and "task-..." do not match.
    re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9]{20,}"),
    # Written in two pieces so that this file does not match itself.
    re.compile(r"-----BEGIN .{0,100}?PRIVATE " r"KEY-----"),
)
ASSIGNMENT = re.compile(
    r"""(?:password|secret|api_?key|token)(?:_key)?["']?"""
    r"""(?:\s*:\s*[A-Za-z_]\w*)?\s*[:=]\s*"""
    r"""(?P<quote>["'])(?P<value>(?:\\.|(?!(?P=quote))[^\\])+)(?P=quote)""",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SecretHit:
    relative: Path
    line: int
    preview: str


def preview(value):
    # Four characters of a very short value would be the whole of it.
    return (value[:4] if len(value) > 4 else "") + "****"


def line_secrets(line):
    """Return one masked preview for each secret on the line."""
    spans = []
    for pattern in TOKEN_PATTERNS:
        spans.extend(match.span() for match in pattern.finditer(line))
    for match in ASSIGNMENT.finditer(line):
        start, end = match.span("value")
        if not any(start < taken_end and taken < end for taken, taken_end in spans):
            spans.append((start, end))
    return [preview(line[start:end]) for start, end in sorted(spans)]


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read(SIZE_LIMIT)


def decode(data):
    """Return the text, or None for a binary file."""
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16", errors="replace")
    if b"\0" in data:
        return None
    return data.decode("utf-8-sig", errors="replace")


def wanted(item):
    folders = item.relative.parts[:-1]
    return (
        item.length < SIZE_LIMIT
        # .env is where secrets belong, and this tool never opens it.
        and not env_name(item.relative)
        and not any(name.casefold() in SKIPPED_FOLDERS for name in folders)
    )


def find_secrets(inventory):
    hits = []
    for item in filter(wanted, inventory.files):
        try:
            data = read_bytes(inventory.root / item.relative)
        except OSError as exc:
            inventory.problems.append(
                ScanProblem(item.relative, "read contents", describe(exc))
            )
            continue
        text = decode(data)
        if text is None:
            continue
        for number, line in enumerate(text.split("\n"), start=1):
            hits.extend(
                SecretHit(item.relative, number, shown) for shown in line_secrets(line)
            )
    inventory.problems.sort(key=lambda problem: path_order(problem.relative))
    return hits
