"""The show command streams a large catalog manifest without a second full JSON string."""
import contextlib
import hashlib
import importlib.util
import json
import tempfile
import tracemalloc
import unittest
from pathlib import Path
from unittest.mock import patch

TOOL = Path(__file__).resolve().parents[1] / "skills/agent-patterns/scripts/pattern_tool.py"
spec = importlib.util.spec_from_file_location("pattern_tool_show_storage", TOOL)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


def make_catalog(root, tags):
    skill = root / "example-notes"
    manifest = {
        "id": "agent-pattern.example-notes.v1",
        "skill": "example-notes",
        "title": "Example notes",
        "summary": "Sort example notes.",
        "category": "documentation",
        "tags": tags,
        "maturity": "community",
        "risk_level": "low",
        "capabilities": ["notes"],
        "requires_human_gate": False,
        "source": "SKILL.md",
        "maintained_as": "skill-first",
    }
    path = skill / "references" / "pattern-manifest.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    source = skill / "SKILL.md"
    source.write_text(
        "---\nname: example-notes\ndescription: Sort example notes.\n---\n"
        "## Workflow\nSort.\n## Failure Modes\nMissing note.\n## Done When\nSorted.\n",
        encoding="utf-8",
    )
    expected = (json.dumps(manifest, indent=2, ensure_ascii=False) +
                f"\nsource_skill: {source}\n").encode("utf-8")
    return expected


class ShowOutputStorage(unittest.TestCase):
    def test_large_manifest_streams_exact_public_json(self):
        # Fixed-width ordinary tags keep the input and output deterministic.
        tags = [f"example-{i:06d}-" + "x" * 48 for i in range(65_536)]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "skills"
            expected = make_catalog(root, tags)
            output = Path(tmp) / "output.txt"
            with patch.object(tool, "SKILLS_ROOT", root), output.open("w", encoding="utf-8") as stream:
                tracemalloc.start()
                try:
                    with contextlib.redirect_stdout(stream):
                        code = tool.main(["show", "example-notes.v1"])
                    _, peak = tracemalloc.get_traced_memory()
                finally:
                    tracemalloc.stop()
            actual = output.read_bytes()
            self.assertEqual(code, 0)
            self.assertEqual(actual, expected)
            digest = hashlib.sha256(actual.rsplit(b"\nsource_skill: ", 1)[0]).hexdigest()
            print(f"show bytes={len(actual)} json_sha256={digest} peak={peak}")
            # Decoding the public manifest needs space for the parsed tags;
            # retaining a complete second JSON string is avoidable.
            self.assertLess(peak, 14 * 1024 * 1024)

    def test_small_unicode_and_escaped_metadata_preserves_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "skills"
            expected = make_catalog(root, ["Café", "東 京", 'literal "quote"', "a\\b"])
            output = Path(tmp) / "output.txt"
            with patch.object(tool, "SKILLS_ROOT", root), output.open("w", encoding="utf-8") as stream:
                with contextlib.redirect_stdout(stream):
                    self.assertEqual(tool.main(["show", "agent-pattern.example-notes.v1"]), 0)
            self.assertEqual(output.read_bytes(), expected)

    def test_restricted_encoding_does_not_emit_partial_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "skills"
            make_catalog(root, ["Café"])
            output = Path(tmp) / "output.txt"
            with patch.object(tool, "SKILLS_ROOT", root), output.open("w", encoding="ascii") as stream:
                with contextlib.redirect_stdout(stream), self.assertRaises(UnicodeEncodeError):
                    tool.main(["show", "example-notes.v1"])
            self.assertEqual(output.read_bytes(), b"")
