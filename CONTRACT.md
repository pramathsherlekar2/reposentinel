\# JSON contract (repocheck.py --json)



Shared by the text report, the --json output and the dashboard.



```json

{

  "verdict": "BLOCK",
&#x20; "folder": "samples/messy",

&#x20; "simulated": true,

&#x20; "health\_score": 45,

&#x20; "files\_scanned": 38,

  "checks": {"readme": "found", "licence": "found", "gitignore": "found",
             "tests": "missing", "env_tracked": 1},

&#x20; "findings": \[

&#x20;   {"rank": 1, "title": ".env file tracked in Git", "severity": "critical", "score": 10,

&#x20;    "evidence": "config/.env is in HEAD",

&#x20;    "advice": "Remove it from Git (git rm --cached) and rotate its keys",
     "steps": ["Change every key or password in the file; Git history still holds them.",
               "Run git rm --cached on the file, which keeps your local copy.",
               "Make sure .env is listed in .gitignore, then commit.",
               "See docs/ENV_GUIDE.md for a safe .env example."]}

&#x20; ],

&#x20; "passed": \["Licence found"],

&#x20; "summary\_note": "Fix the tracked .env file first and rotate its keys.",

&#x20; "not\_checked": \["Code logic", "Security of the code itself", "Code quality", "Whether tests pass", "What .env files contain"]

}

```



\- checks.tests is "found" or "missing": found means a folder named tests or test (any letter case, any depth), or a file named test_*.py or *_test.py. Skipped folders and links are not searched.

\- not_scanned lists {"path", "reason"} for each link or unreadable entry

\- if the scan cannot run, --json prints only {"error": "<message>"}; the exit code is 2 for a missing folder or a file, 1 otherwise

\- every finding has "steps": 2 to 5 short actions; .env findings end with a pointer to docs/ENV_GUIDE.md

\- verdict is "BLOCK" if any finding is critical, "NEEDS REVIEW" if any is high or medium, else "READY FOR HUMAN REVIEW". It is also the first line of the text report and --note

\- --fail-on <critical|high|medium|low> exits with code 1 if any finding is at or above that severity

\- severity is one of: critical, high, medium, low

\- findings are sorted by score, highest first

\- simulated is true for the bundled sample and demo folders

\- "Possible secret in code" findings are critical, score 10, with evidence "<file>:<line> <first 4 characters>****"; the full value is never output

