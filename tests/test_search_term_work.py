"""Repeated query terms need one normalization and match per distinct spelling."""
import contextlib
import importlib.util
import io
import unittest
from pathlib import Path
from unittest.mock import patch

TOOL = Path(__file__).resolve().parents[1] / "skills/agent-patterns/scripts/pattern_tool.py"
spec = importlib.util.spec_from_file_location("pattern_tool_term_work", TOOL)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


def run_search(query):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        status = tool.search_patterns(query)
    return status, out.getvalue()


class SearchTermWork(unittest.TestCase):
    def test_repeated_normalized_terms_preserve_catalog_results(self):
        expected = run_search("context")
        self.assertTrue(expected[1])
        normalize = tool.search_text
        work = {"term": 0, "contains": 0}

        class Observed(str):
            def __contains__(self, value):
                work["contains"] += 1
                return super().__contains__(value)

        def observe(value):
            if value in ("context", "CONTEXT"):
                work["term"] += 1
                return normalize(value)
            return Observed(normalize(value))

        with patch.object(tool, "search_text", observe):
            self.assertEqual(run_search("context CONTEXT " * 512), expected)
        print("term normalizations:", work["term"], "substring checks:", work["contains"])
        self.assertEqual(work["term"], 2)
        self.assertEqual(work["contains"], len(tool.load_patterns()))

    def test_search_semantic_controls(self):
        for distinct, repeated in [
            ("context", " context\tCONTEXT\ncontext "),
            ("context review", "review context REVIEW context"),
            ("unlikely-absent-token", "unlikely-absent-token UNLIKELY-ABSENT-TOKEN"),
            ("café", "CAFÉ cafe\u0301 café"),
            ("context unlikely-absent-token", "context context unlikely-absent-token"),
        ]:
            with self.subTest(distinct=distinct):
                self.assertEqual(run_search(repeated), run_search(distinct))
        with self.assertRaisesRegex(tool.PatternToolError, "search query must not be empty"):
            run_search(" \t\n")
