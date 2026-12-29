"""Only level-two headings contribute to catalog section validation."""
import importlib.util
import tracemalloc
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "skills/agent-patterns/scripts/pattern_tool.py"
spec = importlib.util.spec_from_file_location("other_heading_storage", SCRIPT)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class OtherHeadingStorage(unittest.TestCase):
    def test_unindexed_heading_text_is_not_copied(self):
        for prefix, char in (("# ", "x"), ("   ### ", "漢"), ("##not-a-heading ", "x")):
            with self.subTest(prefix=prefix, char=char):
                source = "## Workflow\n" + prefix + char * 2_000_000 + "\n## Done When"
                tracemalloc.start()
                try:
                    result = tool.skill_section_headings(source)
                    _, peak = tracemalloc.get_traced_memory()
                finally:
                    tracemalloc.stop()
                self.assertEqual(result, {"## Workflow", "## Done When"})
                print("unindexed heading peak bytes:", prefix, peak)
                self.assertLess(peak, 512 * 1024)

    def test_level_and_separator_controls(self):
        for sep in ("\n", "\r\n", "\r"):
            for indent in range(5):
                p = " " * indent
                for name in ("## Valid", "##\tTabbed", "# One", "### Three",
                             "#### Four", "##### Five", "###### Six", "##Joined",
                             "##", "## ", "##\u00a0No"):
                    text = sep.join(("## First", p + name, "## Last"))
                    headings = {"## First", "## Last"}
                    if indent < 4 and name in ("## Valid", "##\tTabbed"):
                        headings.add("## " + name[3:])
                    self.assertEqual(tool.skill_section_headings(text), headings)
