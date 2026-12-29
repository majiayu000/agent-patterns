"""Checking ordinary nonblank metadata does not need a trimmed copy."""
import importlib.util
import json
import tracemalloc
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills/agent-patterns/scripts/pattern_tool.py"
spec = importlib.util.spec_from_file_location("pattern_tool_nonblank", SCRIPT)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class MetadataNonblank(unittest.TestCase):
    def setUp(self):
        self.valid = json.loads(
            (ROOT / "skills/skill-lifeguard/references/pattern-manifest.json").read_text(encoding="utf-8")
        )

    def test_large_padded_metadata_peak(self):
        value = " " + "ordinary catalog text " * 100_000 + " "
        manifest = dict(self.valid, title=value, summary=value, category=value,
                        tags=[value], capabilities=[value])
        tracemalloc.start()
        try:
            errors = tool.validate_manifest_fields(manifest)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        print("metadata validation peak bytes:", peak)
        self.assertEqual(errors, [])
        self.assertLess(peak, 128 * 1024)

    def test_whitespace_and_delimiter_controls(self):
        for value in ("", " ", "\u2003\u00a0", "\t\n", " x ", "é", "\u200b"):
            for field in ("title", "summary", "category", "tags", "capabilities"):
                with self.subTest(value=value, field=field):
                    input_value = [value] if field in ("tags", "capabilities") else value
                    errors = tool.validate_manifest_fields(dict(self.valid, **{field: input_value}))
                    self.assertEqual(bool(errors), not bool(value.strip()))
        for field in ("title", "summary"):
            self.assertEqual(tool.validate_manifest_fields(dict(self.valid, **{field: "a\tb"})),
                             [f"{field} must not contain tabs or line breaks"])
