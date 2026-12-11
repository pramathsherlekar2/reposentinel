# RepoSentinel

## What RepoSentinel does

RepoSentinel scans a project folder, ranks findings by risk with evidence and a fix for each, gives a health score, and shows a "Review first" summary. It is rule-based, uses only the Python standard library, and makes no AI or external API calls.

## How to run

```sh
py repocheck.py samples/bad
py repocheck.py samples/bad --json
```

Start the local dashboard and open `http://127.0.0.1:8000`:

```sh
py dashboard.py
```

Run the tests:

```sh
py -B -m unittest discover -s tests
```

## Merge gate

The first line of the report and of `--note` is a verdict, also in `--json` as `verdict`:

| Verdict | When |
|---|---|
| `BLOCK` | any critical finding |
| `NEEDS REVIEW` | any high or medium finding |
| `READY FOR HUMAN REVIEW` | only low findings, or none |

The verdict covers only what this tool checks. It does not mean the code is safe to merge.

To fail a script or CI job, set the lowest severity that should fail it:

```sh
python repocheck.py samples/good --fail-on critical
```

The workflow in `.github/workflows/reposentinel.yml` runs the tests and this command on every push.

## Fixes

`--fix` makes one small fix. By default it is a dry run that prints the exact change; add `--apply` to make it.

```sh
python repocheck.py path/to/project --fix readme
python repocheck.py path/to/project --fix gitignore --apply
python repocheck.py path/to/project --fix env-example
```

| Fix | What it does | Refuses when |
|---|---|---|
| `readme` | Creates a `README.md` template with the folder name, top-level files and TODO sections | any README exists |
| `gitignore` | Creates `.gitignore`, or appends `.env` if it is missing. No line is removed | the file is linked or not plain text |
| `env-example` | Writes `.env.example` with the key names from `.env`, without values | `.env.example` exists, or there is no `.env` |

Fixes stay inside the folder, never run Git and never overwrite a file. They refuse to run on `samples/` and `demo/`, so copy a folder first to try them. Check `.env.example` before committing it, and note that adding `.env` to `.gitignore` does not untrack a file already committed.

## What this check can tell you

- Whether a README, licence, and `.gitignore` are present at the root
- `.env` files present on disk or tracked in Git (by name only)
- Possible secrets in text files under 1 MiB: AWS, GitHub and `sk-` style keys, private key headers, and quoted passwords, secrets, API keys and tokens. Only the first 4 characters are shown. `.env` files, `docs/` and `tests/` are not searched, and no match does not prove there are no secrets
- Files over 1 MiB and empty files
- Linked folders it did not scan
- Folders or entries it could not read

## What still needs a human

- Code quality and logic
- Whether tests pass
- What `.env` files contain (values are never shown)
- Contents of linked folders
- Anything inside skipped folders like `node_modules` or `.git`

## Privacy

RepoSentinel opens text files under 1 MiB to look for secrets, and never prints a full secret. It does not open `.env` files, except that `--fix env-example` reads `.env` to copy the key names. Nothing is sent anywhere. The dashboard binds to `127.0.0.1` only and only scans the bundled sample and demo folders.

## Built on

Built on the Synapse_7 starter from AiNexus-Club, with the [DEVLOG](DEVLOG.md) bugs fixed and the ranker, JSON contract, "Review first" summary, and local dashboard added.

# Repo Health Checker

Read [PS.md](PS.md) for the challenge and [START-HERE.md](START-HERE.md) for a quick walkthrough.

This is for the first pass over someone else's project folder.
I usually want to see the readme, licence and ignore file before getting
into the source. The report also points out .env files and sizes.

## How to run

```sh
python repocheck.py samples/good
```

For a short Markdown note to paste into a pull request comment:

```sh
python repocheck.py samples/bad --note
```

Python 3.10 or newer. Try `samples/bad`, `samples/messy`, or your own folder
as the argument. Add `--full` to see paths past the first ten in each list.
The size cutoff is 1 MiB.

If Git is available, it checks which .env paths are in HEAD. For a plain
folder it only shows what's on disk. The tool searches other text files for secrets, and reads .env only for --fix env-example, to copy key names.

Exit 0 is success, 1 is a read problem, a `--fail-on` match or a refused fix, and 2 is a bad argument.
For my small set of checks, run `python -B -m unittest discover -s tests`.
See [my notes](DEVLOG.md) for where I left it.
