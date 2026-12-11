import json
import unittest

from build_snapshot import SNAPSHOT_DIR, snapshot_files
from dashboard import ALLOWED_FOLDERS, PROJECT_ROOT


class SnapshotTests(unittest.TestCase):
    def test_saved_results_match_the_scanner(self):
        for file_name, expected in snapshot_files().items():
            with self.subTest(file=file_name):
                saved = (SNAPSHOT_DIR / file_name).read_text(encoding="utf-8")
                self.assertEqual(saved, expected, "run: python build_snapshot.py")

    def test_hosted_routes_cover_every_folder(self):
        config = json.loads((PROJECT_ROOT / "vercel.json").read_text(encoding="utf-8"))
        routes = {
            (rule["source"], rule["has"][0]["value"]): rule["destination"]
            for rule in config["rewrites"]
        }
        wanted = {}
        for name in ALLOWED_FOLDERS:
            wanted[("/scan", name)] = f"/snapshot/{name}.json"
            wanted[("/note", name)] = f"/snapshot/{name}.md"
        self.assertEqual(routes, wanted)
        self.assertEqual(config["outputDirectory"], "dashboard")
        self.assertIsNone(config["framework"])


if __name__ == "__main__":
    unittest.main()
