"""Source validation scans Markdown body without copying the entire body."""
import importlib.util
import tracemalloc
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "skills/agent-patterns/scripts/pattern_tool.py"
spec = importlib.util.spec_from_file_location("heading_body_storage", SCRIPT)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class HeadingBodyStorage(unittest.TestCase):
    def test_large_body_with_frontmatter(self):
        text = "---\nname: sample\ndescription: Sample\n---\n## Workflow\n" + ("x" * 4095 + "\n") * 1024 + "## Done When"
        tracemalloc.start()
        try:
            headings = tool.skill_section_headings(text)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(headings, {"## Workflow", "## Done When"})
        print(f"heading scan peak={peak}")
        self.assertLess(peak, 512 * 1024)

    def test_frontmatter_offset_preserves_physical_line_semantics(self):
        prefix = "---\nname: sample\n## Not Body\n---\n"
        for body in ("", "## Workflow", "## Workflow\r## Done When",
                     "## Workflow\r\n## Done When\n",
                     "~~~\n## Hidden\n~~~\n## Workflow",
                     "<!--\r\n## Hidden\n-->\n## Done When",
                     "Inline\u2028## Not A Heading\n## Workflow",
                     "<pre>\r## Hidden\r</pre>\r## Workflow"):
            with self.subTest(body=body):
                self.assertEqual(tool.skill_section_headings(prefix + body),
                                 tool.skill_section_headings(body))
