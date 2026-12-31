"""Validate required sections without building an index of unrelated titles."""
import importlib.util
from pathlib import Path
import tempfile
import tracemalloc
import unittest
from unittest.mock import patch


script = Path(__file__).resolve().parents[1] / "skills/agent-patterns/scripts/pattern_tool.py"
spec = importlib.util.spec_from_file_location("pattern_tool_required_titles", script)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class RequiredHeadingStorage(unittest.TestCase):
    def test_validation_does_not_retain_unrelated_titles(self):
        text = "---\nname: sample\ndescription: Example\n---\n"
        text += "".join(f"## Example {i}\n" for i in range(16384))
        text += "## Failure Modes (details)\n## Failure Modes\n## Workflows\n"
        text += "~~~text\n## Workflow\n~~~\n<!--\n## Done When\n-->\n"
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "SKILL.md"
            source.touch()
            # Measure the validator's scratch space, excluding the source itself.
            with patch.object(Path, "read_text", return_value=text):
                tracemalloc.start()
                try:
                    errors = tool.validate_source_skill(source, "sample")
                    _, peak = tracemalloc.get_traced_memory()
                finally:
                    tracemalloc.stop()
        self.assertEqual(errors, [
            "SKILL.md missing required section: ## Workflow",
            "SKILL.md missing required section: ## Done When",
        ])
        print(f"required heading scratch: {peak} bytes")
        self.assertLess(peak, 256 * 1024)
        # Callers requesting the complete index must still get every title.
        self.assertEqual(len(tool.skill_section_headings(text)), 16387)
