"""A fenced code line need not be copied just to reject a closing fence."""
import importlib.util
import tracemalloc
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "skills/agent-patterns/scripts/pattern_tool.py"
spec = importlib.util.spec_from_file_location("fenced_line_storage", SCRIPT)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class FencedLineStorage(unittest.TestCase):
    def test_large_fenced_line(self):
        for char in ("x", "\u6c49"):
            with self.subTest(char=ascii(char)):
                text = "## Workflow\n```\n" + char * 4_194_304 + "\n## Hidden\n```\n## Done When"
                tracemalloc.start()
                try:
                    headings = tool.skill_section_headings(text)
                    _, peak = tracemalloc.get_traced_memory()
                finally:
                    tracemalloc.stop()
                self.assertEqual(headings, {"## Workflow", "## Done When"})
                print("fenced line scan peak:", ascii(char), peak)
                self.assertLess(peak, 512 * 1024)

    def test_closure_controls(self):
        for fence in ("```", "~~~~"):
            for ending in ("\n", "\r", "\r\n"):
                with self.subTest(fence=fence, ending=repr(ending)):
                    text = ending.join((
                        "## Visible", fence, fence[:-1], "## Still Hidden",
                        "    " + fence, "## Also Hidden", fence + "x", "## Hidden Again",
                        "   " + fence + fence[0] + " \t", "## Visible Again",
                        "<pre>", "## Raw Hidden", "</pre>", "## Last",
                    ))
                    self.assertEqual(tool.skill_section_headings(text),
                                     {"## Visible", "## Visible Again", "## Last"})
