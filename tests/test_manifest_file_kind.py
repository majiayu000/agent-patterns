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
            # A sibling skill with references but no manifest must still
            # be ignored; only an existing nonregular entry is invalid.
            (root / "other-skill/references").mkdir(parents=True)
            (root / "other-skill/references/other.json").write_text("{}")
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
            missing = cli("list")
            self.assertEqual(missing.returncode, 1)
            self.assertIn("no pattern-manifest.json files found", missing.stderr)
            self.assertEqual(missing.stdout, "")

            if hasattr(os, "mkfifo"):
                os.mkfifo(manifest)
                with self.subTest(kind="FIFO"):
                    result = cli("list")
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, "")
                    self.assertIn(f"{manifest}: manifest path is not a file", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)

    def test_literal_manifest_case_and_linked_reference_directory(self):
        source = Path(__file__).resolve().parents[1] / "skills"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tool = root / "agent-patterns/scripts/pattern_tool.py"
            tool.parent.mkdir(parents=True)
            shutil.copyfile(source / "agent-patterns/scripts/pattern_tool.py", tool)
            skill = root / "skill-lifeguard"
            skill.mkdir()
            shutil.copyfile(source / skill.name / "SKILL.md", skill / "SKILL.md")
            refs = root / "linked-refs"
            refs.mkdir()
            try:
                (skill / "references").symlink_to(refs, target_is_directory=True)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            original = source / skill.name / "references/pattern-manifest.json"
            upper = refs / "pattern-manifest.JSON"
            shutil.copyfile(original, upper)
            manifest = skill / "references/pattern-manifest.json"

            def cli():
                return subprocess.run(
                    [sys.executable, str(tool), "list"], capture_output=True,
                    text=True, timeout=2,
                )

            # Retain the historical literal lookup behavior for each
            # interpreter and filesystem, including alternate case.
            literal_matches = list(root.glob("*/references/pattern-manifest.json"))
            result = cli()
            self.assertEqual(result.returncode, 0 if literal_matches else 1)
            if literal_matches:
                self.assertEqual(len(result.stdout.splitlines()), 1)
            else:
                self.assertIn("no pattern-manifest.json files found", result.stderr)
            upper.unlink()

            valid = root / "manifest.json"
            shutil.copyfile(original, valid)
            upper.symlink_to(valid)
            literal_matches = list(root.glob("*/references/pattern-manifest.json"))
            result = cli()
            self.assertEqual(result.returncode, 0 if literal_matches else 1)
            if literal_matches:
                self.assertEqual(len(result.stdout.splitlines()), 1)
            valid.unlink()
            literal_matches = list(root.glob("*/references/pattern-manifest.json"))
            result = cli()
            self.assertEqual(result.returncode, 1)
            if literal_matches:
                self.assertIn(f"{manifest}: manifest path is not a file", result.stderr)
            else:
                self.assertIn("no pattern-manifest.json files found", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            upper.unlink()

            # The canonical dangling link in a linked references directory
            # is reported on all supported interpreters and filesystems.
            (refs / manifest.name).symlink_to(valid)
            result = cli()
            self.assertEqual(result.returncode, 1)
            self.assertIn(f"{manifest}: manifest path is not a file", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
