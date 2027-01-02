"""Discover literal manifests without materializing unrelated reference entries."""
import contextlib
import importlib.util
import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SKILLS = Path(__file__).resolve().parents[1] / "skills"
SCRIPT = SKILLS / "agent-patterns/scripts/pattern_tool.py"


def load_tool():
    spec = importlib.util.spec_from_file_location("catalog_discovery_test", SCRIPT)
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    return tool


class ManifestDiscoveryStorageTest(unittest.TestCase):
    def test_catalog_list_does_not_buffer_unrelated_reference_entries(self):
        tool = load_tool()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            refs = root / "skill-lifeguard/references"
            missing = root / "no-manifest/references"
            refs.mkdir(parents=True)
            missing.mkdir(parents=True)
            shutil.copyfile(SKILLS / "skill-lifeguard/references/pattern-manifest.json",
                            refs / tool.MANIFEST_NAME)
            # A skill can bundle many reference resources; an ordinary
            # references directory without a manifest is not a catalog entry.
            for i in range(4096):
                (refs / f"reference-{i:04}.md").touch()
                (missing / f"reference-{i:04}.md").touch()
            # Observe the public glob results, independent of how each
            # Python interpreter implements the underlying filesystem scan.
            original_glob = Path.glob
            unrelated = 0

            def observed_glob(path, pattern, *args, **kwargs):
                nonlocal unrelated
                for child in original_glob(path, pattern, *args, **kwargs):
                    if child.parent in (refs, missing) and child.name != tool.MANIFEST_NAME:
                        unrelated += 1
                    yield child

            out = io.StringIO()
            with (patch.object(tool, "SKILLS_ROOT", root), patch.object(Path, "glob", observed_glob),
                  contextlib.redirect_stdout(out)):
                status = tool.main(["list"])
            self.assertEqual(status, 0)
            self.assertEqual(out.getvalue(),
                             "agent-pattern.skill-lifeguard.v1\trunnable\tskill-lifeguard\t"
                             "Skill Lifeguard (Reliable Skill Pattern)\n")
            print(f"unrelated reference entries yielded: {unrelated}")
            self.assertEqual(unrelated, 0)

    def test_dangling_link_recovered_when_literal_glob_omits_it(self):
        tool = load_tool()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            refs = root / "skill-lifeguard/references"
            refs.mkdir(parents=True)
            manifest = refs / tool.MANIFEST_NAME
            try:
                manifest.symlink_to(root / "missing.json")
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            original_glob = Path.glob

            def old_glob(path, pattern, *args, **kwargs):
                matches = original_glob(path, pattern, *args, **kwargs)
                if path == root and pattern == f"*/references/{tool.MANIFEST_NAME}":
                    return (candidate for candidate in matches if candidate != manifest)
                return matches

            out, err = io.StringIO(), io.StringIO()
            with (patch.object(tool, "SKILLS_ROOT", root), patch.object(Path, "glob", old_glob),
                  contextlib.redirect_stdout(out), contextlib.redirect_stderr(err)):
                self.assertEqual(tool.main(["list"]), 1)
            self.assertEqual(out.getvalue(), "")
            self.assertIn(f"{manifest}: manifest path is not a file", err.getvalue())
            self.assertNotIn("Traceback", err.getvalue())
