"""A catalog lookup must not silently select the first of two identical IDs."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class CatalogIdentity(unittest.TestCase):
    def test_colliding_ids_do_not_select_a_source_by_folder_order(self):
        skills = Path(__file__).resolve().parents[1] / "skills"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tool = root / "agent-patterns/scripts/pattern_tool.py"
            tool.parent.mkdir(parents=True)
            shutil.copyfile(skills / "agent-patterns/scripts/pattern_tool.py", tool)
            for name in ("review-gate", "skill-lifeguard"):
                target = root / name / "references"
                target.mkdir(parents=True)
                shutil.copyfile(skills / name / "SKILL.md", target.parent / "SKILL.md")
                shutil.copyfile(skills / name / "references/pattern-manifest.json", target / "pattern-manifest.json")

            def cli(*args):
                return subprocess.run([sys.executable, str(tool), *args], capture_output=True, text=True)

            path = root / "skill-lifeguard/references/pattern-manifest.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["id"] = "agent-pattern.review-gate.v2"
            path.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(cli("validate").returncode, 0)
            self.assertIn("skill-lifeguard", cli("show", "review-gate.v2").stdout)

            first = root / "review-gate/references/pattern-manifest.json"
            original = first.read_text(encoding="utf-8")
            nested = json.loads(original)
            nested["id"] = "agent-pattern.agent-pattern.review-gate.v2"
            first.write_text(json.dumps(nested), encoding="utf-8")
            self.assertEqual(cli("validate").returncode, 0)
            exact = cli("show", data["id"])
            self.assertEqual(exact.returncode, 0, exact.stderr)
            self.assertIn('"skill": "skill-lifeguard"', exact.stdout,
                          "abbreviated alias shadowed an exact catalog ID")
            self.assertIn('"skill": "review-gate"', cli("show", nested["id"]).stdout)
            first.write_text(original, encoding="utf-8")

            data["id"] = "agent-pattern.review-gate.v1"
            path.write_text(json.dumps(data), encoding="utf-8")
            for args in (("validate",), ("show", data["id"]), ("show", "review-gate.v1"),
                         ("list",), ("search", "review")):
                with self.subTest(command=args):
                    result = cli(*args)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("duplicate", result.stderr)
                    self.assertIn(data["id"], result.stderr)
                    self.assertIn("skill-lifeguard", result.stderr)
                    self.assertIn("review-gate", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
                    self.assertEqual(result.stdout, "")
