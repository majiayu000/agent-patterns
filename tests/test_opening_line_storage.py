"""Search can discard a long first line before reading metadata."""
import importlib.util
import tempfile
import tracemalloc
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "skills/agent-patterns/scripts/pattern_tool.py"
spec = importlib.util.spec_from_file_location("pattern_tool_opening_line", TOOL)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class OpeningLineStorage(unittest.TestCase):
    def test_bounded_first_line(self):
        tail = b"\nname: sample\ndescription: Amber\n---\nbody"
        cases = [
            (b"x" * 4_194_304 + tail, ""),
            (b"---" + b" \t" * 2_097_152 + tail, "Amber"),
            (b"---" + b" " * 4_194_304 + b"x" + tail, ""),
            (b"---" + b" " * 4_194_304, ""),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "SKILL.md"
            for raw, expected in cases:
                with self.subTest(prefix=raw[:8], length=len(raw)):
                    source.write_bytes(raw)
                    tracemalloc.start()
                    try:
                        result = tool.read_skill_description(source)
                        _, peak = tracemalloc.get_traced_memory()
                    finally:
                        tracemalloc.stop()
                    self.assertEqual(result, expected)
                    self.assertLess(peak, 1024 * 1024)

    def test_opening_line_matches_full_parser(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "SKILL.md"
            for marker in (b"", b"-", b"--", b"---", b"----", b"\xef\xbb\xbf---", b" ---", b"---x", b"---\xc2\xa0"):
                for space in (b"", b" \t", b" " * 65535, b"\t" * 65536, b" " * 65537):
                    for end in (b"", b"\n", b"\r", b"\r\n"):
                        raw = marker + space + end + b"name: sample\ndescription: Amber\n---\nbody"
                        source.write_bytes(raw)
                        self.assertEqual(tool.read_skill_description(source), tool.parse_frontmatter(source.read_text(encoding="utf-8-sig")).get("description", ""))
            source.write_bytes(b"x" * 131072 + b"\xff")
            self.assertEqual(tool.read_skill_description(source), "")
