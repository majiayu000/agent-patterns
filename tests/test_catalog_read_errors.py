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
