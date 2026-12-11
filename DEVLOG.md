# Sneha's notes

**7 Oct** — I started this after reviewing a zipped project on the bus. I kept scrolling past build folders just to find the readme.

**12 Oct** — I tried dumping every path to the terminal. That was fine for my small folder and miserable on a class project. I pulled that print out.

**26 Oct** — I tried it on a new folder before copying the project into it. It quit with a message about max and I didn't get a report.

**6 Nov** — The room booking folder has a lowercase licence file. The report says License is missing. I don't get why this happens.

**9 Nov** — In my bare sample I can count one file by hand but the size section says it checked two entries. I tried a directory link to a large export. The export never showed up.

**11 Nov** — I wanted it to tell me what to look at first. For now I still read the whole page myself.

---

## Bugs fixed

**1. Empty folder crash**
- Wrong: scanning an empty folder ended in a traceback.
- Cause: `size_notes()` called `max()` on an empty list with no default.
- Fix: `max(..., default=0)`.
- Test: `test_empty_folder` in `tests/test_repos.py` and `tests/test_errors.py`.

**2. Licence detection was case-sensitive**
- Wrong: `license.md` or `licence` was reported as missing.
- Cause: only the exact names `LICENSE` and `LICENSE.md` were looked up.
- Fix: `license`, `licence` and `copying` match in any case, plain or with `.md` or `.txt`.
- Test: `test_lowercase_licence` and `test_license_variants` in `tests/test_repos.py`.

**3. Size section counted folders as files**
- Wrong: a folder holding one file showed two entries checked.
- Cause: `size_notes()` was given every inventory entry, folders included.
- Fix: it receives files only, and the row reads "Files checked".
- Test: `test_folders_are_not_counted_as_files` and `test_size_section_with_file_and_subfolder` in `tests/test_repos.py`.

**4. Skipped linked folders were easy to miss**
- Wrong: a linked folder's contents never showed up, and the report gave only a bare path.
- Cause: links are skipped on purpose, but the report did not say they went unscanned.
- Fix: still not followed; each one is listed as "Not scanned: link".
- Test: `test_junction_is_reported` and `test_symlinked_folder_is_reported` in `tests/test_repos.py` (the symlink test is skipped where Windows does not allow symlinks).

## What we added

- **Review first:** the top three findings at the head of the report.
- **Ranked findings:** each with a severity, a score and evidence.
- **Health score:** 0-100, lowered by each finding.
- **`--json`:** machine-readable report, described in `CONTRACT.md`.
- **Tests check:** reports when no test folder or test file is found.
- **Clean messages:** for missing, empty and unreadable folders, without tracebacks.
- **`--note`:** a short Markdown note for a pull request comment.
- **Step-by-step fixes:** 2-5 plain actions on every finding.
- **Merge gate:** a verdict and `--fail-on <severity>`.
- **GitHub Actions CI:** runs the tests and the gate on every push.
- **Secret Guard:** finds likely secrets and shows only a masked preview.
- **`--fix`:** `readme`, `gitignore` and `env-example`; preview first, then `--apply`; refuses `samples/` and `demo/`.
- **Local dashboard:** compare with good, what-if score and report download.
- **`docs/ENV_GUIDE.md`:** how to store environment variables safely.
- **Demo folder:** `demo/leaky-app`, simulated, with fake secrets.

## Sample results

| Folder | Health | Verdict |
|---|---|---|
| `demo/leaky-app` (simulated) | 4/100 | BLOCK |
| `samples/bad` | 43/100 | NEEDS REVIEW |
| `samples/messy` | 70/100 | NEEDS REVIEW |
| `samples/good` | 94/100 | READY FOR HUMAN REVIEW |

## Still open / future scope

- Before/after scan comparison
- Cleanup of junk files
- More languages
- Dependency checks
- A GitHub App

No AI was used inside the tool: every check is rule-based, with no external API calls.
