import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from checks import ONE_MIB, EnvChecks, Findings, RootChecks, SizeChecks, review
from git_files import Revision
from inventory import Inventory, Item, ScanProblem, collect
from ranker import checks, health_score, rank, summary_note
from render import report_text
from secret_guard import SecretHit


REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLES = REPO_ROOT / "samples"
SCRIPT = REPO_ROOT / "repocheck.py"


class RankerSampleTests(unittest.TestCase):
    def test_samples_good(self):
        findings = review(collect(SAMPLES / "good"))
        ranked = rank(findings)

        self.assertFalse(
            any(item["severity"] in ("critical", "high") for item in ranked)
        )
        self.assertGreater(health_score(ranked), 80)
        self.assertEqual([item["title"] for item in ranked], ["No tests found"])
        self.assertEqual(health_score(ranked), 94)
        self.assertEqual(
            checks(findings),
            {
                "readme": "found",
                "licence": "found",
                "gitignore": "found",
                "tests": "missing",
                "env_tracked": 0,
            },
        )

    def test_samples_bad(self):
        findings = review(collect(SAMPLES / "bad"))
        ranked = rank(findings)

        self.assertEqual(
            checks(findings),
            {
                "readme": "missing",
                "licence": "missing",
                "gitignore": "missing",
                "tests": "missing",
                "env_tracked": 0,
            },
        )
        self.assertEqual([item["rank"] for item in ranked], list(range(1, len(ranked) + 1)))
        self.assertEqual(ranked[0]["severity"], "high")
        self.assertEqual(ranked[0]["score"], 7)
        self.assertEqual(ranked[0]["evidence"], "local/.env")
        self.assertEqual(
            ranked[0]["advice"],
            "Add .env to .gitignore before committing",
        )
        self.assertEqual([item["score"] for item in ranked], [7, 4, 4, 2, 2])
        self.assertEqual(health_score(ranked), 43)

        note = summary_note(ranked)
        for item in ranked[:3]:
            self.assertIn(item["advice"], note)


class RankerRuleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = (Path(self.temp.name) / "repo").resolve()
        self.root.mkdir()

    def put(self, relative, data=b"ok"):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_on_disk_env_with_gitignore_is_not_high(self):
        self.put("README.md")
        self.put("LICENSE")
        self.put(".gitignore", b".env\n")
        self.put("local/.env", b"SECRET=1")
        self.put("tests/notes.txt")

        ranked = rank(review(collect(self.root)))
        self.assertEqual(ranked, [])
        self.assertEqual(health_score(ranked), 100)

    def test_tracked_env_in_git_and_committed_only(self):
        inventory = Inventory(self.root, entries=[Item(Path("tests"), 0, True)])
        findings = Findings(
            inventory=inventory,
            root_checks=RootChecks(Path("README.md"), Path("LICENSE"), Path(".gitignore")),
            size_checks=SizeChecks(0, 0, 0, 0, [], []),
            env_checks=EnvChecks(
                revision=Revision((Path(".env"), Path("config/.env"))),
                on_disk_only=[],
                committed_only=[Path("config/.env")],
                both=[Path(".env")],
            ),
        )
        ranked = rank(findings)

        self.assertEqual(len(ranked), 2)
        for item in ranked:
            self.assertEqual(item["severity"], "critical")
            self.assertEqual(item["score"], 10)
            self.assertEqual(
                item["advice"],
                "Remove it from Git (git rm --cached) and rotate its keys",
            )
        self.assertEqual({item["evidence"] for item in ranked}, {".env", "config/.env"})
        self.assertEqual(checks(findings)["env_tracked"], 2)
        self.assertEqual(health_score(ranked), 40)

    def test_git_head_tracked_env_integration(self):
        if shutil.which("git") is None:
            self.skipTest("git is not installed")
        self.put("README.md")
        self.put("LICENSE")
        self.put(".gitignore", b"*.log\n")
        self.put("config/.env", b"KEY=123")
        for args in (
            ["init", "-q"],
            ["add", "README.md", "LICENSE", ".gitignore", "config/.env"],
            [
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.invalid",
                "commit",
                "-qm",
                "init",
            ],
        ):
            subprocess.run(["git", "-C", os.fspath(self.root), *args], check=True)

        findings = review(collect(self.root))
        ranked = rank(findings)
        self.assertEqual(checks(findings)["env_tracked"], 1)
        self.assertEqual(ranked[0]["severity"], "critical")
        self.assertEqual(ranked[0]["score"], 10)
        self.assertEqual(ranked[0]["evidence"], "config/.env")

    def test_over_limit_empty_problems_and_links(self):
        empty_items = [
            Item(Path("a/one.txt"), 0, False),
            Item(Path("b/two.txt"), 0, False),
            Item(Path("c/three.txt"), 0, False),
            Item(Path("d/four.txt"), 0, False),
        ]
        big_item = Item(Path("assets/bundle.bin"), ONE_MIB + 1, False)
        inventory = Inventory(
            root=self.root,
            entries=[*empty_items, big_item, Item(Path("tests"), 0, True)],
            skipped_links=[Path("vendor/link")],
            problems=[ScanProblem(Path("locked/secret.txt"), "read details", "permission denied")],
        )
        findings = Findings(
            inventory=inventory,
            root_checks=RootChecks(Path("README.md"), Path("LICENSE"), Path(".gitignore")),
            size_checks=SizeChecks(
                candidates=5,
                largest=ONE_MIB + 1,
                on_disk=ONE_MIB + 1,
                regular_count=5,
                empty=empty_items,
                over_limit=[big_item],
            ),
            env_checks=EnvChecks(
                revision=Revision((), "No Git checkout here."),
                on_disk_only=[],
                committed_only=[],
                both=[],
            ),
        )
        ranked = rank(findings)

        self.assertEqual([item["score"] for item in ranked], [6, 3, 2, 1])
        self.assertEqual([item["rank"] for item in ranked], [1, 2, 3, 4])

        self.assertEqual(ranked[0]["severity"], "high")
        self.assertEqual(ranked[0]["evidence"], "assets/bundle.bin")

        self.assertEqual(ranked[1]["severity"], "medium")
        self.assertEqual(ranked[1]["advice"], "Check these files by hand; they could not be read")

        self.assertEqual(ranked[2]["severity"], "low")
        self.assertEqual(ranked[2]["evidence"], "vendor/link")
        self.assertEqual(ranked[2]["advice"], "Check the linked folder by hand")

        self.assertEqual(ranked[3]["severity"], "low")
        self.assertIn("4", ranked[3]["evidence"])
        self.assertIn("a/one.txt", ranked[3]["evidence"])
        self.assertIn("b/two.txt", ranked[3]["evidence"])
        self.assertIn("c/three.txt", ranked[3]["evidence"])
        self.assertNotIn("d/four.txt", ranked[3]["evidence"])
        self.assertEqual(ranked[3]["advice"], "Remove them or add content")

    def test_health_score_floor_and_summary_note(self):
        many = [
            {
                "rank": i,
                "title": f"Item {i}",
                "severity": "critical",
                "score": 10,
                "evidence": f"f{i}/.env",
                "advice": f"Fix {i}",
            }
            for i in range(1, 6)
        ]
        self.assertEqual(health_score(many), 0)
        note = summary_note(many)
        self.assertIn("Fix 1", note)
        self.assertIn("Fix 2", note)
        self.assertIn("Fix 3", note)
        self.assertNotIn("Fix 4", note)
        self.assertEqual(summary_note([]), "No problems found.")


class TestsCheckTests(unittest.TestCase):
    def scan(self, *files):
        with tempfile.TemporaryDirectory() as temp:
            root = (Path(temp) / "project").resolve()
            root.mkdir()
            for relative in files:
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"ok")
            proc = subprocess.run(
                [sys.executable, os.fspath(SCRIPT), os.fspath(root), "--json"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return json.loads(proc.stdout), report_text(review(collect(root)))

    def test_tests_found(self):
        for relative in (
            "tests/notes.txt",
            "src/pkg/Test/notes.txt",
            "src/test_app.py",
            "app_test.py",
        ):
            with self.subTest(relative=relative):
                data, text = self.scan(relative)
                self.assertEqual(data["checks"]["tests"], "found")
                self.assertIn("Tests found", data["passed"])
                self.assertNotIn("No tests found", [item["title"] for item in data["findings"]])
                self.assertRegex(text, r"Tests \(any folder\) +found")

    def test_tests_missing(self):
        # None of these count: wrong names, a file called "tests", a skipped folder.
        data, text = self.scan(
            "testing/app.py", "contest.py", "tests", "node_modules/pkg/tests/a.js"
        )
        self.assertEqual(data["checks"]["tests"], "missing")
        self.assertNotIn("Tests found", data["passed"])
        self.assertRegex(text, r"Tests \(any folder\) +missing")
        finding = next(item for item in data["findings"] if item["title"] == "No tests found")
        self.assertEqual((finding["severity"], finding["score"]), ("low", 2))
        self.assertEqual(finding["evidence"], "No tests/ folder or test_*.py files in project")
        self.assertEqual(
            finding["advice"], "Ask the author how this code is checked before merging."
        )


DONE_STEP = "Done when: re-run RepoSentinel and this finding is gone."


class StepsTests(unittest.TestCase):
    def every_kind_of_finding(self):
        """Findings built by hand so that every rule fires once."""
        root = Path("project").resolve()
        empty = [Item(Path("empty.txt"), 0, False)]
        big = [Item(Path("big.bin"), ONE_MIB + 1, False)]
        findings = Findings(
            inventory=Inventory(
                root=root,
                skipped_links=[Path("vendor/link")],
                problems=[ScanProblem(Path("locked"), "list folder", "permission denied")],
            ),
            root_checks=RootChecks(None, None, None),
            size_checks=SizeChecks(2, ONE_MIB + 1, ONE_MIB + 1, 2, empty, big),
            env_checks=EnvChecks(
                revision=Revision((Path(".env"),)),
                on_disk_only=[Path("local/.env")],
                committed_only=[],
                both=[Path(".env")],
            ),
            secrets=[SecretHit(Path("app.py"), 4, "ghp_****")],
        )
        return rank(findings)

    def test_every_finding_has_three_to_five_steps_and_done_step(self):
        ranked = self.every_kind_of_finding()
        self.assertEqual(len({item["title"] for item in ranked}), 11)
        for item in ranked:
            with self.subTest(title=item["title"]):
                self.assertTrue(3 <= len(item["steps"]) <= 5)
                self.assertTrue(all(isinstance(s, str) and s for s in item["steps"]))
                self.assertEqual(item["steps"][-1], DONE_STEP)

        by_title = {item["title"]: item["steps"] for item in ranked}
        self.assertIn("See docs/ENV_GUIDE.md.", " ".join(by_title[".env file tracked in Git"]))
        self.assertIn(
            "See docs/ENV_GUIDE.md.",
            " ".join(by_title[".env file present without .gitignore"]),
        )
        self.assertIn("See docs/ENV_GUIDE.md.", " ".join(by_title["Possible secret in code"]))
        self.assertIn("--fix readme", " ".join(by_title["Missing README"]))
        self.assertIn("--fix gitignore", " ".join(by_title["Missing .gitignore"]))
        self.assertIn("choosealicense.com", " ".join(by_title["Missing LICENSE"]))
        self.assertIn("unittest discover", " ".join(by_title["No tests found"]))
        self.assertIn("Git LFS", " ".join(by_title["File over 1 MiB"]))

    def test_steps_appear_in_json_text_and_note(self):
        outputs = {}
        for flag in ((), ("--json",), ("--note",)):
            proc = subprocess.run(
                [sys.executable, os.fspath(SCRIPT), "samples/bad", *flag],
                cwd=REPO_ROOT,
                capture_output=True,
                encoding="utf-8",
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            outputs[flag[0] if flag else "text"] = proc.stdout

        top = json.loads(outputs["--json"])["findings"][:3]
        for item in top:
            for step in item["steps"]:
                self.assertIn(f"   - {step}", outputs["text"])
                self.assertIn(f"   - {step}", outputs["--note"])


class RepocheckJsonTests(unittest.TestCase):
    def test_repocheck_json_on_samples_bad(self):
        proc = subprocess.run(
            [sys.executable, os.fspath(SCRIPT), os.fspath(SAMPLES / "bad"), "--json"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)

        expected_keys = {
            "verdict",
            "folder",
            "simulated",
            "health_score",
            "files_scanned",
            "folders_opened",
            "checks",
            "findings",
            "not_scanned",
            "passed",
            "summary_note",
            "not_checked",
        }
        self.assertEqual(set(data.keys()), expected_keys)
        self.assertEqual(data["folder"], "samples/bad")
        self.assertTrue(data["simulated"])
        self.assertEqual(data["files_scanned"], 1)
        self.assertEqual(data["folders_opened"], 2)
        self.assertEqual(data["passed"], [])
        self.assertEqual(
            data["not_checked"],
            [
                "Code logic",
                "Security of the code itself",
                "Code quality",
                "Whether tests pass",
                "What .env files contain",
            ],
        )

        scores = [item["score"] for item in data["findings"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertEqual([item["rank"] for item in data["findings"]], list(range(1, len(scores) + 1)))

    def test_repocheck_json_passed_and_plain_text_unchanged(self):
        json_proc = subprocess.run(
            [sys.executable, os.fspath(SCRIPT), "samples/good", "--json"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(json_proc.returncode, 0, json_proc.stderr)
        data = json.loads(json_proc.stdout)
        self.assertTrue(data["simulated"])
        self.assertEqual(
            data["passed"],
            ["README found", "Licence found", ".gitignore found"],
        )

        text_proc = subprocess.run(
            [sys.executable, os.fspath(SCRIPT), "samples/good"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(text_proc.returncode, 0, text_proc.stderr)
        self.assertTrue(
            text_proc.stdout.startswith("Verdict: READY FOR HUMAN REVIEW\nRepo health for good")
        )


class ReportReviewFirstTests(unittest.TestCase):
    def test_samples_bad_shows_review_first_at_top(self):
        findings = review(collect(SAMPLES / "bad"))
        text = report_text(findings)
        sections = text.split("\n\n")

        self.assertEqual(sections[0], "Verdict: NEEDS REVIEW\nRepo health for bad")
        self.assertTrue(sections[1].startswith("Review first\nHealth score: 43/100\n"))
        self.assertIn("1. [HIGH \u00b7 7] .env file present without .gitignore", sections[1])
        self.assertIn("   Evidence: local/.env", sections[1])
        self.assertIn("   Fix: Add .env to .gitignore before committing", sections[1])
        self.assertIn("2. [MEDIUM \u00b7 4] ", sections[1])
        self.assertIn("3. [MEDIUM \u00b7 4] ", sections[1])
        self.assertNotIn("4. [LOW \u00b7 2] ", sections[1])

        self.assertTrue(sections[2].startswith("Root files\n"))
        self.assertTrue(sections[3].startswith("File sizes\n"))
        self.assertTrue(sections[4].startswith("Environment files\n"))
        self.assertTrue(sections[5].startswith("Scan coverage\n"))
        self.assertTrue(sections[6].startswith("Summary: "))

    def test_samples_good_shows_missing_tests_in_review_first(self):
        findings = review(collect(SAMPLES / "good"))
        text = report_text(findings)
        sections = text.split("\n\n")

        self.assertEqual(sections[0], "Verdict: READY FOR HUMAN REVIEW\nRepo health for good")
        self.assertTrue(sections[1].startswith("Review first\nHealth score: 94/100\n"))
        self.assertIn("No tests found", sections[1])
        self.assertTrue(sections[2].startswith("Root files\n"))
        self.assertTrue(sections[-1].startswith("Summary: 3/3 root files"))


if __name__ == "__main__":
    unittest.main()
