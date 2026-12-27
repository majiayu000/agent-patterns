"""The catalog must distinguish actual YAML booleans/nulls from strings."""
import unittest
import test_source_description


class PlainSymbolWhitespace(unittest.TestCase):
    def test_literal_whitespace_preserves_plain_strings(self):
        fixture = test_source_description.SourceDescription()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        for token in ("false", "ON", "Null", "~"):
            for ch in ("\u00a0", "\u2003", "\u202f"):
                for value in (ch + token, token + ch, token + ch + " # note",
                              "\n  " + ch + token, token + "\n  " + ch,
                              "\n  " + ch + "\n  " + token):
                    with self.subTest(value=value):
                        result = fixture.cli(value, "validate")
                        self.assertEqual(result.returncode, 0, result.stderr)
                        found = fixture.cli(value, "search", token)
                        self.assertIn("agent-pattern.ci-failure-diagnosis.v1", found.stdout)

    def test_actual_nonstring_and_string_controls(self):
        fixture = test_source_description.SourceDescription()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        for token in ("false", "ON", "Null", "~"):
            for value in (token, token + " # note", "\n  " + token, token + "\u2028"):
                with self.subTest(value=value):
                    result = fixture.cli(value, "validate")
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertIn("SKILL.md description must not be empty", result.stderr)
            for value in ("'" + token + "'", "|\n  " + token, token + " explanation"):
                with self.subTest(value=value):
                    self.assertEqual(fixture.cli(value, "validate").returncode, 0)
