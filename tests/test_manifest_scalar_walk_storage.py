"""The manifest scalar walk keeps memory proportional to nesting, not width."""
import importlib.util
import tracemalloc
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "skills/agent-patterns/scripts/pattern_tool.py"
spec = importlib.util.spec_from_file_location("pattern_tool_scalar_walk", TOOL)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class ScalarWalkStorage(unittest.TestCase):
    def test_wide_catalog_collections_do_not_copy_references(self):
        values = ["ordinary tag"] * 131_072
        metadata = {f"key-{i}": "ordinary value" for i in range(65_536)}
        for label, value in (("list", values), ("object", metadata)):
            with self.subTest(collection=label):
                tracemalloc.start()
                try:
                    tool.validate_unicode_scalars(value)
                    _, peak = tracemalloc.get_traced_memory()
                finally:
                    tracemalloc.stop()
                print(f"{label} scalar walk peak bytes: {peak}")
                self.assertLess(peak, 128 * 1024)

    def test_nested_scalar_walk_matches_existing_validation(self):
        tool.validate_unicode_scalars({
            "name": "Café", "options": [None, True, 3, {"東京": "🟢"}, [], {}]
        })
        # Existing behavior does not require Python recursion depth.
        nested = "final"
        for _ in range(1500):
            nested = [nested]
        tool.validate_unicode_scalars(nested)
        for value in (
            ["ordinary", {"name": "\ud800"}],
            {"nested": [{"\udfff": "ordinary"}]},
        ):
            with self.subTest(value=repr(value)):
                with self.assertRaisesRegex(tool.PatternToolError, "unpaired Unicode surrogate"):
                    tool.validate_unicode_scalars(value)
