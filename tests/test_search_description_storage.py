"""Catalog search retains only frontmatter, not a large source body."""
import importlib.util
import tempfile
import tracemalloc
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "skills/agent-patterns/scripts/pattern_tool.py"
spec = importlib.util.spec_from_file_location("pattern_tool_description_storage", TOOL)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class SearchDescriptionStorage(unittest.TestCase):
    def test_large_body_is_drained_without_retaining_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "SKILL.md"
            with source.open("wb") as out:
                out.write(b"---\nname: sample\ndescription: Amber totals\n---\n")
                for _ in range(64):
                    out.write(b"x" * 65536)
            tracemalloc.start()
            try:
                actual = tool.read_skill_description(source)
                _, peak = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()
            self.assertEqual(actual, "Amber totals")
            self.assertLess(peak, 1024 * 1024)

    def test_streamed_prefix_matches_full_source_parser(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "SKILL.md"
            cases = [
                b"\xef\xbb\xbf--- \r\nname: sample\r\ndescription: Amber\r\n---\t \r\nbody",
                b"---\rname: sample\rdescription: Amber\r---\rbody",
                b"---\n---\ndescription: Amber\n---\nbody",
                b"---\n\n---\ndescription: Amber\n---\nbody",
                b"---\ndescription: Amber\n---",
                b"---\ndescription: >-\n  Amber\n  totals\n---\nbody",
                b"not frontmatter\n---\ndescription: Amber\n---\n",
                b"---\ndescription: Amber\nno end",
                b"---\ndescription: Amber\n---\n" + b"x" * 131072 + b"\xff",
            ]
            for raw in cases:
                with self.subTest(raw=raw[:64]):
                    source.write_bytes(raw)
                    try:
                        expected = tool.parse_frontmatter(source.read_text(encoding="utf-8-sig")).get("description", "")
                    except UnicodeDecodeError:
                        expected = ""
                    self.assertEqual(tool.read_skill_description(source), expected)
