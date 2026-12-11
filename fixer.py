"""Small, careful fixes. Nothing is written unless apply() is called."""

import os
import re
from dataclasses import dataclass
from pathlib import Path

from note import code_span
from secret_guard import SIZE_LIMIT, decode, line_secrets


TOOL_DIR = Path(__file__).resolve().parent
SHARED_FOLDERS = (TOOL_DIR / "samples", TOOL_DIR / "demo")
ENV_LINE = re.compile(r"(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)")


class FixError(Exception):
    """The fix was refused or could not be written."""


@dataclass(frozen=True)
class Plan:
    path: Path
    text: str
    append: bool = False
    skipped: int = 0


def names_in(root):
    return sorted(os.listdir(root), key=lambda name: (name.casefold(), name))


def read_plain_file(path):
    """Read a file that really lives in the folder: no links, nothing huge."""
    if path.is_symlink() or not path.is_file():
        raise FixError(f"{path.name} is linked or not a regular file; not touching it.")
    details = path.stat()
    if details.st_nlink > 1:
        raise FixError(f"{path.name} is linked to another file; not touching it.")
    if details.st_size >= SIZE_LIMIT:
        raise FixError(f"{path.name} is 1 MiB or more; not touching it.")
    return path.read_bytes()


def plan_readme(root):
    existing = [name for name in names_in(root) if name.casefold().startswith("readme")]
    if existing:
        raise FixError(f"A README already exists: {existing[0]}")
    files = [
        name for name in names_in(root)
        if (root / name).is_file() and not (root / name).is_symlink()
    ]
    listing = [f"- {code_span(name)}" for name in files] or ["None"]
    lines = [
        f"# {root.name}",
        "",
        "## What it does",
        "",
        "TODO",
        "",
        "## How to run",
        "",
        "TODO",
        "",
        "## Top-level files",
        "",
        *listing,
    ]
    return Plan(root / "README.md", "\n".join(lines) + "\n")


def plan_gitignore(root):
    path = root / ".gitignore"
    if not os.path.lexists(path):
        return Plan(path, ".env\n")
    data = read_plain_file(path)
    if b"\0" in data:
        raise FixError(".gitignore is not plain text (it may be UTF-16); edit it by hand.")
    lines = data.removeprefix(b"\xef\xbb\xbf").splitlines()
    if any(line.rstrip() in (b".env", b"**/.env") for line in lines):
        return None
    newline = "\r\n" if b"\r\n" in data else "\n"
    start = "" if not data or data.endswith((b"\n", b"\r")) else newline
    return Plan(path, f"{start}.env{newline}", append=True)


def closes(text, quote):
    """True if text holds a quote that is not escaped with a backslash."""
    return re.search(rf"(?<!\\){quote}", text) is not None


def env_keys(text):
    """Return (keys, skipped line count). Only names are ever returned.

    Anything that might be the rest of a value is skipped, never guessed at.
    """
    keys, skipped = [], 0
    closing = None  # the quote that ends a value spread over several lines
    in_block = continued = False
    for raw in text.splitlines():
        line = raw.strip()
        if closing:
            if closes(line, closing):
                closing = None
            skipped += 1
            continue
        if in_block:
            in_block = not line.startswith("-----END")
            skipped += 1
            continue
        if continued:
            continued = line.endswith("\\")
            skipped += 1
            continue
        if not line or line.startswith("#"):
            continue
        if line.startswith("-----BEGIN"):
            in_block = True
            skipped += 1
            continue

        match = ENV_LINE.fullmatch(line)
        if not match:
            skipped += 1
            continue
        key, value = match.group(1), match.group(2).strip()
        quote = value[:1]
        if quote in ("'", '"') and not closes(value[1:], quote):
            closing = quote
        elif "-----BEGIN" in value and "-----END" not in value:
            in_block = True
        continued = value.endswith("\\")
        # A name that itself looks like a secret is not copied.
        if line_secrets(key):
            skipped += 1
        elif key not in keys:
            keys.append(key)
    return keys, skipped


def plan_env_example(root):
    if any(name.casefold() == ".env.example" for name in names_in(root)):
        raise FixError(".env.example already exists.")
    if ".env" not in names_in(root):
        raise FixError("There is no .env file at the top of this folder.")
    text = decode(read_plain_file(root / ".env"))
    if text is None:
        raise FixError(".env is not a text file.")
    keys, skipped = env_keys(text)
    if not keys:
        raise FixError("No KEY= lines were found in .env.")
    return Plan(root / ".env.example", "".join(f"{key}=\n" for key in keys), skipped=skipped)


PLANNERS = {
    "readme": plan_readme,
    "gitignore": plan_gitignore,
    "env-example": plan_env_example,
}
FIX_KINDS = tuple(PLANNERS)


def plan_fix(root, kind):
    """Return the change to make, or None if nothing is needed. Writes nothing."""
    if any(root.is_relative_to(shared) for shared in SHARED_FOLDERS):
        raise FixError(
            "samples/ and demo/ are shared data; copy the folder somewhere else first."
        )
    try:
        return PLANNERS[kind](root)
    except OSError as exc:
        raise FixError(f"Could not read the folder: {exc.strerror or type(exc).__name__}") from None


def apply(plan):
    # "x" fails if anything is already there, so a file is never overwritten.
    mode = "ab" if plan.append else "xb"
    try:
        with open(plan.path, mode) as handle:
            handle.write(plan.text.encode("utf-8", errors="backslashreplace"))
    except OSError as exc:
        reason = exc.strerror or type(exc).__name__
        raise FixError(f"Could not write {plan.path.name}: {reason}") from None


def describe_plan(plan, applied):
    if plan is None:
        return ".env is already listed in .gitignore. Nothing to change."
    if applied:
        first = f"{'Appended to' if plan.append else 'Created'} {plan.path}:"
    else:
        first = f"Dry run. Would {'append to' if plan.append else 'create'} {plan.path}:"
    lines = [first]
    lines += [f"+ {line}".rstrip() for line in plan.text.strip("\r\n").splitlines()]
    if plan.skipped:
        lines.append(f"{plan.skipped} line(s) of .env were not KEY= lines and were left out.")
    if not applied:
        lines.append("Nothing was changed. Add --apply to make this change.")
    return "\n".join(lines)
