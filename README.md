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
folder it only shows what's on disk. The tool reads names, never .env contents.

Exit 0 is a completed scan, 1 is a read problem, and 2 is a bad argument.
For my small set of checks, run `python -B -m unittest discover -s tests`.
See [my notes](DEVLOG.md) for where I left it.
