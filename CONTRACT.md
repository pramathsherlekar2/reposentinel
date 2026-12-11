\# JSON contract (repocheck.py --json)



Shared by the text report, the --json output and the dashboard.



```json

{

&#x20; "folder": "samples/messy",

&#x20; "simulated": true,

&#x20; "health\_score": 45,

&#x20; "files\_scanned": 38,

&#x20; "findings": \[

&#x20;   {"rank": 1, "title": ".env file tracked in Git", "severity": "critical", "score": 10,

&#x20;    "evidence": "config/.env is in HEAD",

&#x20;    "advice": "Remove it from Git (git rm --cached) and rotate its keys"}

&#x20; ],

&#x20; "passed": \["Licence found"],

&#x20; "summary\_note": "Fix the tracked .env file first and rotate its keys.",

&#x20; "not\_checked": \["Code quality", "Whether tests pass", "What .env files contain"]

}

```



\- severity is one of: critical, high, medium, low

\- findings are sorted by score, highest first

\- simulated is true for the bundled sample folders

