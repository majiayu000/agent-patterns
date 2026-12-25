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

    def test_nonregular_manifest_does_not_block_or_traceback(self):
        import os

        source = Path(__file__).resolve().parents[1] / "skills"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tool = root / "agent-patterns/scripts/pattern_tool.py"
            tool.parent.mkdir(parents=True)
            shutil.copyfile(source / "agent-patterns/scripts/pattern_tool.py", tool)
            manifest = root / "skill-lifeguard/references/pattern-manifest.json"
            manifest.parent.mkdir(parents=True)
            shutil.copyfile(source / "skill-lifeguard/SKILL.md", manifest.parents[1] / "SKILL.md")
            valid = root / "manifest.json"
            shutil.copyfile(source / "skill-lifeguard/references/pattern-manifest.json", valid)

            def cli(*args):
                return subprocess.run(
                    [sys.executable, str(tool), *args], capture_output=True,
                    text=True, timeout=2,
                )

            try:
                manifest.symlink_to(valid)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            self.assertEqual(cli("validate").returncode, 0)
            valid.unlink()
            for args in (("validate",), ("list",), ("search", "skill"),
                         ("show", "skill-lifeguard.v1")):
                with self.subTest(kind="dangling symlink", command=args):
                    result = cli(*args)
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, "")
                    self.assertIn(f"{manifest}: manifest path is not a file", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
            manifest.unlink()

            if hasattr(os, "mkfifo"):
                os.mkfifo(manifest)
                with self.subTest(kind="FIFO"):
                    result = cli("list")
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, "")
                    self.assertIn(f"{manifest}: manifest path is not a file", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
