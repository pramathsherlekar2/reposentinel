\# How to store environment variables safely



> Example only. These values are fake.



\## .env.example (commit this file)

```

\# Copy this file to .env and fill in real values

APP\_NAME=my-project

DATABASE\_URL=postgres://user:password@localhost:5432/mydb

API\_KEY=your-api-key-here

DEBUG=false

```



\## Steps

1\. Put real values in `.env` (never commit it).

2\. Add `.env` to `.gitignore`.

3\. Commit `.env.example` with key names and placeholder values only, so teammates know what to fill in.

4\. If a real key was ever committed: run `git rm --cached .env`, commit, and change (rotate) the key, because it is still in the Git history.



\## Do not

\- Paste keys into code files, README, screenshots or chat.

\- Share `.env` over WhatsApp or email.

