"""ASCII manifest text needs no UTF-8 scratch copy during scalar checks."""
import importlib.util
import tracemalloc
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "skills/agent-patterns/scripts/pattern_tool.py"
spec = importlib.util.spec_from_file_location("manifest_ascii_storage", SCRIPT)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class ManifestAsciiStorage(unittest.TestCase):
    def test_ascii_validation_avoids_full_temporary_encoding(self):
        data = {"summary": "ordinary ASCII catalog text " * 150_000,
                "tags": ["plain", "Café", "東京", "🌱"]}
        tracemalloc.start()
        try:
            self.assertIsNone(tool.validate_unicode_scalars(data))
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        print("scalar validation temporary peak:", peak)
        self.assertLess(peak, 512 * 1024)

    def test_ordinary_mixed_unicode_values(self):
        value = {"ASCII": ["", "Résumé", "日本語", "🌱"],
                 "中文": {"nested": ["abc", "e\u0301"]}}
        self.assertIsNone(tool.validate_unicode_scalars(value))
        self.assertEqual(tool.manifest_object(list(value.items())), value)
