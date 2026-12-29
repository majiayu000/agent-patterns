"""Ordinary prose cannot open a template or contribute a section heading."""
import importlib.util
import tracemalloc
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "skills/agent-patterns/scripts/pattern_tool.py"
spec = importlib.util.spec_from_file_location("prose_line_storage", SCRIPT)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class ProseLineStorage(unittest.TestCase):
    def test_large_nonstructural_line(self):
        for char, prefix in (("x", ""), ("\u6c49", "   "), ("x", "    #")):
            with self.subTest(char=ascii(char), prefix=prefix):
                text = "## Workflow\n" + prefix + char * 4_194_304 + "\n## Done When"
                tracemalloc.start()
                try:
                    headings = tool.skill_section_headings(text)
                    _, peak = tracemalloc.get_traced_memory()
                finally:
                    tracemalloc.stop()
                self.assertEqual(headings, {"## Workflow", "## Done When"})
                print("ordinary prose scan peak:", ascii(char), repr(prefix), peak)
                self.assertLess(peak, 512 * 1024)

    def test_prefix_and_indentation_controls(self):
        for sep in ("\n", "\r", "\r\n"):
            for spaces in range(5):
                prefix = " " * spaces
                with self.subTest(sep=repr(sep), spaces=spaces):
                    text = sep.join((prefix + "## Visible", prefix + "```",
                                     "## Inside Fence", prefix + "```",
                                     prefix + "<!--", "## Inside Comment", prefix + "-->",
                                     prefix + "<pre>", "## Inside Raw", prefix + "</pre>",
                                     prefix + "<div>", "## Inside HTML", "",
                                     "## Final"))
                    expected = ({"## Visible", "## Final"} if spaces < 4 else
                                {"## Inside Fence", "## Inside Comment",
                                 "## Inside Raw", "## Inside HTML", "## Final"})
                    self.assertEqual(tool.skill_section_headings(text), expected)
