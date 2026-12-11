import os
from dataclasses import dataclass, field
from pathlib import Path

from git_files import Revision, committed_env, env_name
from inventory import Inventory, Item, path_order
from secret_guard import SecretHit, find_secrets


ONE_MIB = 1024 * 1024
README_NAMES = (
    "readme.md",
    "readme",
    "readme.rst",
    "readme.txt",
    "readme.adoc",
    "readme.markdown",
)
LICENSE_NAMES = tuple(
    stem + suffix
    for stem in ("license", "licence", "copying")
    for suffix in ("", ".md", ".txt")
)


@dataclass(frozen=True)
class RootChecks:
    readme: Path | None
    license: Path | None
    gitignore: Path | None

    @property
    def count(self):
        return sum(path is not None for path in (self.readme, self.license, self.gitignore))


@dataclass(frozen=True)
class SizeChecks:
    candidates: int
    largest: int
    on_disk: int
    regular_count: int
    empty: list[Item]
    over_limit: list[Item]


@dataclass(frozen=True)
class EnvChecks:
    revision: Revision
    on_disk_only: list[Path]
    committed_only: list[Path]
    both: list[Path]


@dataclass(frozen=True)
class Findings:
    inventory: Inventory
    root_checks: RootChecks
    size_checks: SizeChecks
    env_checks: EnvChecks
    secrets: list[SecretHit] = field(default_factory=list)

    @property
    def has_tests(self):
        return any(is_test_entry(item) for item in self.inventory.entries)


def is_test_entry(item):
    name = item.relative.name
    if item.directory:
        return name.casefold() in ("tests", "test")
    return name.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py"))


def first_match(casefolded, names):
    return next((casefolded[name] for name in names if name in casefolded), None)


def root_docs(files):
    root_files = {item.relative.name: item.relative for item in files if item.at_root}
    casefolded = {}
    for name, relative in root_files.items():
        casefolded.setdefault(name.casefold(), relative)

    readme = first_match(casefolded, README_NAMES)
    license_path = first_match(casefolded, LICENSE_NAMES)
    return RootChecks(readme, license_path, root_files.get(".gitignore"))


def size_notes(files):
    largest = max((item.length for item in files), default=0)
    oversized = [item for item in files if item.length > ONE_MIB]
    # oversized.sort(key=lambda entry: entry.relative)
    oversized.sort(key=lambda entry: (-entry.length, path_order(entry.relative)))
    empty = [item for item in files if item.length == 0]
    return SizeChecks(
        candidates=len(files),
        largest=largest,
        on_disk=sum(item.length for item in files),
        regular_count=len(files),
        empty=empty,
        over_limit=oversized,
    )


def env_notes(root, files):
    revision = committed_env(root)
    present = {item.relative for item in files if env_name(item.relative)}
    committed = set(revision.env_paths)
    # The scan skips some folders and links, so ask the disk about the rest.
    for relative in committed - present:
        path = root / relative
        if os.path.isfile(path) or os.path.islink(path):
            present.add(relative)
    return EnvChecks(
        revision,
        sorted(present - committed, key=path_order),
        sorted(committed - present, key=path_order),
        sorted(committed & present, key=path_order),
    )


def review(inventory):
    files = inventory.files
    return Findings(
        inventory,
        root_docs(files),
        size_notes(files),
        env_notes(inventory.root, files),
        find_secrets(inventory),
    )
