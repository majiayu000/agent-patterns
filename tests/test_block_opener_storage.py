"""Opening lines can contain a whole HTML example or a long fence info string."""
import importlib.util
import tracemalloc
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "skills/agent-patterns/scripts/pattern_tool.py"
spec = importlib.util.spec_from_file_location("block_opener_storage", SCRIPT)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class BlockOpenerStorage(unittest.TestCase):
    def test_long_openers_do_not_copy_the_line(self):
        for prefix, suffix in (
            ("  <PRE>", "</pre>"),
            ("<!--", "-->"),
            ('<div title="', '">\n'),
            ("~~~", "\n~~~"),
            ("```", "\n```"),
            ("<inline>", ""),
        ):
            for char in ("x", "汉"):
                with self.subTest(prefix=prefix, char=char):
                    text = "## First\n" + prefix + char * 2_097_152 + suffix + "\n## Last"
                    tracemalloc.start()
                    try:
                        headings = tool.skill_section_headings(text)
                        _, peak = tracemalloc.get_traced_memory()
                    finally:
                        tracemalloc.stop()
                    self.assertEqual(headings, {"## First", "## Last"})
                    self.assertLess(peak, 512 * 1024)

    def test_openers_are_bounded_by_physical_lines(self):
        for newline in ("\r", "\n", "\r\n"):
            for opening, closing in (
                ("<pre", "</PRE>"), ("<div", ""), ("<!--", "-->"),
                ("```py", "```"), ("   ~~~", "~~~~"),
            ):
                with self.subTest(newline=newline, opening=opening):
                    text = newline.join(("## First", opening, "## Hidden", closing, "## Last"))
                    self.assertEqual(tool.skill_section_headings(text), {"## First", "## Last"})
