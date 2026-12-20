"""Catalog diagnostics for a directory in place of the manifest file."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class ManifestFileKind(unittest.TestCase):
    def test_manifest_directory_names_source_without_traceback(self):
        source = Path(__file__).resolve().parents[1] / "skills"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tool = root / "agent-patterns/scripts/pattern_tool.py"
            tool.parent.mkdir(parents=True)
            shutil.copyfile(source / "agent-patterns/scripts/pattern_tool.py", tool)
            manifest = root / "review-gate/references/pattern-manifest.json"
            manifest.mkdir(parents=True)
            for command in ("validate", "list"):
                with self.subTest(command=command):
                    result = subprocess.run(
                        [sys.executable, str(tool), command], capture_output=True, text=True
                    )
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, "")
                    self.assertIn(f"{manifest}: manifest path is not a file", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
