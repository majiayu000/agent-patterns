"""Ignored HTML block lines are scanned without copying their contents."""
import importlib.util
import tracemalloc
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "skills/agent-patterns/scripts/pattern_tool.py"
spec = importlib.util.spec_from_file_location("html_line_storage", SCRIPT)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class HtmlLineStorage(unittest.TestCase):
    def test_large_ignored_html_lines(self):
        for opening, ending in (
            ("<div>", " \t"),
            ("<pre>", "</PRE>"),
            ("<!--", "-->"),
            ("<?example", "?>"),
            ("<!doctype example", ">"),
            ("<![CDATA[", "]]>"),
        ):
            for char in ("x", "\u6c49"):
                with self.subTest(opening=opening, char=ascii(char)):
                    text = ("## Workflow\n" + opening + "\n" + char * 4_194_304
                            + "\n## Hidden\n" + ending + "\n## Done When")
                    tracemalloc.start()
                    try:
                        headings = tool.skill_section_headings(text)
                        _, peak = tracemalloc.get_traced_memory()
                    finally:
                        tracemalloc.stop()
                    self.assertEqual(headings, {"## Workflow", "## Done When"})
                    print("HTML line scan peak:", opening, ascii(char), peak)
                    self.assertLess(peak, 512 * 1024)

    def test_delimiters_are_line_bounded_and_consume_closing_line(self):
        for newline in ("\n", "\r", "\r\n"):
            for opening, not_end, ending in (
                ("<div>", "\u00a0", " \t"),
                ("<style>", "</script>", "x</STYLE>## not heading"),
                ("<textarea>", "</textArea", "x</TEXTAREA>"),
                ("<!--", "--", "x-->"),
                ("<?example", "?", "x?>"),
                ("<![CDATA[", "]]", "x]]>"),
                ("<!doctype example", "<", "x>"),
            ):
                with self.subTest(opening=opening, newline=repr(newline)):
                    text = newline.join(("## Visible", opening, not_end,
                                         "## Hidden", ending, "## Last"))
                    self.assertEqual(tool.skill_section_headings(text),
                                     {"## Visible", "## Last"})
