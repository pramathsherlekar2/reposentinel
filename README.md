# RepoSentinel

First-pass repository health checker for code reviewers and teams. It scans a project folder, ranks findings by risk with evidence and step-by-step fixes, scores overall health (`0–100`), and prints a **Review first** summary and merge-gate verdict. Python 3.10 or newer, standard library only.

## Features and usage

- **Text report** (with `Verdict`, `Review first`, and full file/size/env/coverage sections; add `--full` to list past the first 10 items):
  ```sh
  python repocheck.py samples/bad
  ```
- **JSON report (`--json`)** matching [CONTRACT.md](CONTRACT.md):
  ```sh
  python repocheck.py samples/bad --json
  ```
- **PR comment note (`--note`)** formatted as Markdown:
  ```sh
  python repocheck.py samples/bad --note
  ```
- **Safe fixes (`--fix`, dry-run by default; add `--apply` to write)** — `--fix` refuses to edit `samples/` or `demo/`, so copy into `work\` first:
  ```powershell
  Copy-Item -Recurse samples\bad work\bad
  python repocheck.py work\bad --fix readme
  python repocheck.py work\bad --fix gitignore --apply
  python repocheck.py work\bad\local --fix env-example --apply
  ```
  Supports `readme` (creates `README.md` template), `gitignore` (creates `.gitignore` or appends `.env`), and `env-example` (copies key names from `.env` without values). Never overwrites existing files or runs Git.
- **Merge gate (`--fail-on`)** — exits `1` if any finding is at or above `critical`, `high`, `medium`, or `low` (`0` = clean/below threshold, `1` = read problem / `--fail-on` match / refused fix, `2` = bad argument):
  ```sh
  python repocheck.py samples/good --fail-on critical
  ```
- **Secret Guard** — checks text files under 1 MiB for AWS (`AKIA...`), GitHub (`ghp_...`), and `sk-` keys, private key headers, and quoted `password` / `secret` / `api_key` / `token` assignments (showing only the first 4 characters; skipping `.env`, `docs/`, and `tests/`):
  ```sh
  python repocheck.py demo/leaky-app
  ```
- **Local dashboard** — serves at `http://127.0.0.1:8000` with the bundled `good`, `bad`, `messy`, and `demo` folders, **Compare with good**, a live **what-if score** projection as you check off fixes, and **Download report (.md)**:
  ```sh
  python dashboard.py
  ```
- **GitHub Actions** — [.github/workflows/reposentinel.yml](.github/workflows/reposentinel.yml) runs `python -m unittest discover -s tests` and `python repocheck.py samples/good --fail-on critical` on every push.

## Sample results

| Folder | Score | Verdict | Notes |
|---|---|---|---|
| `demo/leaky-app` (`demo`) | `4/100` | `BLOCK` | Simulated; hardcoded secrets in code |
| `samples/bad` (`bad`) | `43/100` | `NEEDS REVIEW` | Simulated; `.env` without `.gitignore`, missing root files & tests |
| `samples/messy` (`messy`) | `70/100` | `NEEDS REVIEW` | Simulated; licence present, missing `.gitignore`, README & tests |
| `samples/good` (`good`) | `94/100` | `READY FOR HUMAN REVIEW` | Simulated; root files present, missing `tests/` |

## Verdict rules

| Verdict | Meaning |
|---|---|
| `BLOCK` | At least one `critical` finding |
| `NEEDS REVIEW` | No `critical` findings, at least one `high` or `medium` finding |
| `READY FOR HUMAN REVIEW` | Only `low` findings, or none |

## What this check can tell you

- Whether `README`, licence, `.gitignore`, and `tests/` (or `test_*.py` / `*_test.py`) are present
- `.env` files on disk or tracked in Git `HEAD` (by name only, when Git is available)
- Possible secrets in small text files under 1 MiB (masked previews only)
- Files over 1 MiB and empty files
- Linked folders and unreadable entries that were not scanned

## What needs a human

- Code logic, quality, and security of the code itself
- Whether tests actually exist in non-standard locations and pass
- What `.env` files contain and whether exposed keys were rotated
- Contents of skipped symlinks, mapped folders, and ignored folders (`node_modules`, `.git`, `.venv`, `__pycache__`)

## Privacy

RepoSentinel opens text files under 1 MiB to look for secrets and masks previews (`AKIA****`); full values are never printed. It never opens `.env` files, except when `--fix env-example` reads key names (never values) to write `.env.example`. Nothing is sent over the network, and `dashboard.py` binds to `127.0.0.1` only and only scans the bundled `good`, `bad`, `messy`, and `demo` folders.

## No AI

All checks, severity scores, verdicts, fix plans, summary notes, and Markdown PR reports are deterministic and rule-based, using only the Python standard library. No AI models or external API calls are used.

## Tests and further reading

Run the test suite:

```sh
python -B -m unittest discover -s tests
```

- [DEVLOG.md](DEVLOG.md) — starter notes and known bugs fixed from the Synapse_7 starter (AiNexus-Club)
- [docs/ENV_GUIDE.md](docs/ENV_GUIDE.md) — how to store environment variables safely and rotate leaked keys
- [PS.md](PS.md) and [START-HERE.md](START-HERE.md) — challenge overview and walkthrough

## Hosted demo

The hosted copy on Vercel is a static snapshot: it shows saved results for the four bundled folders and cannot scan anything new. After changing the scanner, samples or demo, rebuild it and commit the result:

```sh
python build_snapshot.py
```

`vercel.json` serves the saved files at `/scan` and `/note`. To scan your own folders, use the tool locally.
