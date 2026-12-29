"""Ordinary ASCII catalog search requires no Unicode normalization."""
import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

TOOL = Path(__file__).resolve().parents[1] / "skills/agent-patterns/scripts/pattern_tool.py"
spec = importlib.util.spec_from_file_location("pattern_ascii_search", TOOL)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class SearchAsciiNormalization(unittest.TestCase):
    def test_ascii_avoids_redundant_normalizations(self):
        values = ["Context Review " * n for n in range(1, 513)]
        original = tool.unicodedata.normalize
        expected = [original("NFC", original("NFD", value).casefold()) for value in values]
        with patch.object(tool.unicodedata, "normalize", wraps=original) as normalize:
            self.assertEqual([tool.search_text(value) for value in values], expected)
            print("ASCII normalization calls:", normalize.call_count)
            self.assertEqual(normalize.call_count, 0)

    def test_unicode_and_ascii_oracle(self):
        values = [
            "", " ABC\tXYZ\n", "".join(map(chr, range(128))),
            "Cafe\u0301", "CAFÉ", "Σίσυφος", "Straße", "İıiI", "\u1f80",
            "a\u0345\u0301", "中文字", "😀", "\ud800",
        ]
        for value in values + [chr(i) for i in range(0, 0x10000, 7)]:
            with self.subTest(value=value):
                expected = tool.unicodedata.normalize(
                    "NFC", tool.unicodedata.normalize("NFD", value).casefold()
                )
                self.assertEqual(tool.search_text(value), expected)
