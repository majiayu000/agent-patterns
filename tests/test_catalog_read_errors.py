"""A copied catalog with unreadable files gives a task-level error, not a Python traceback."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class CatalogReadErrors(unittest.TestCase):
    def test_unreadable_catalog_files(self):
        skills = Path(__file__).resolve().parents[1] / "skills"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tool = root / "agent-patterns/scripts/pattern_tool.py"
            tool.parent.mkdir(parents=True)
            shutil.copyfile(skills / "agent-patterns/scripts/pattern_tool.py", tool)
            skill = root / "skill-lifeguard"
            shutil.copytree(skills / skill.name, skill)
            manifest = skill / "references/pattern-manifest.json"
            source = skill / "SKILL.md"

            def run(*args):
                return subprocess.run([sys.executable, str(tool), *args], capture_output=True, text=True, timeout=5)

            commands = (("list",), ("validate",), ("search", "skill"), ("show", "skill-lifeguard.v1"))
            for args in commands:
                self.assertEqual(run(*args).returncode, 0, args)
            for path, selected in ((manifest, commands), (source, (("validate",), ("search", "skill")))):
                original_mode = path.stat().st_mode
                try:
                    path.chmod(0)
                    try:
                        path.read_bytes()
                    except PermissionError:
                        pass
                    else:
                        self.skipTest("filesystem does not enforce file read permissions")
                    for args in selected:
                        with self.subTest(file=path.name, command=args):
                            result = run(*args)
                            self.assertEqual(result.returncode, 1)
                            self.assertEqual(result.stdout, "")
                            self.assertIn(str(path), result.stderr)
                            self.assertIn("cannot read", result.stderr)
                            self.assertNotIn("Traceback", result.stderr)
                finally:
                    path.chmod(original_mode)
                for args in commands:
                    self.assertEqual(run(*args).returncode, 0, args)

    def test_search_does_not_emit_partial_results_on_late_read_error(self):
        skills = Path(__file__).resolve().parents[1] / "skills"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tool = root / "agent-patterns/scripts/pattern_tool.py"
            tool.parent.mkdir(parents=True)
            shutil.copyfile(skills / "agent-patterns/scripts/pattern_tool.py", tool)
            for name in ("ci-failure-diagnosis", "skill-lifeguard"):
                shutil.copytree(skills / name, root / name)
            late = root / "skill-lifeguard/SKILL.md"
            def search(query):
                return subprocess.run([sys.executable, str(tool), "search", query],
                                      capture_output=True, text=True, timeout=5)
            healthy = search("verification")
            self.assertEqual(healthy.returncode, 0, healthy.stderr)
            self.assertEqual([line.split("\t")[0] for line in healthy.stdout.splitlines()],
                             ["agent-pattern.ci-failure-diagnosis.v1", "agent-pattern.skill-lifeguard.v1"])
            original_mode = late.stat().st_mode
            try:
                late.chmod(0)
                try:
                    late.read_bytes()
                except PermissionError:
                    pass
                else:
                    self.skipTest("filesystem does not enforce file read permissions")
                for query in ("verification", "ci-failure", "no-such-synthetic-term"):
                    with self.subTest(query=query):
                        failed = search(query)
                        self.assertEqual(failed.returncode, 1)
                        self.assertIn(str(late), failed.stderr)
                        self.assertIn("cannot read", failed.stderr)
                        self.assertEqual(failed.stdout, "")
                        self.assertNotIn("Traceback", failed.stderr)
            finally:
                late.chmod(original_mode)
            recovered = search("verification")
            self.assertEqual(recovered.returncode, 0, recovered.stderr)
            self.assertEqual(recovered.stdout, healthy.stdout)
