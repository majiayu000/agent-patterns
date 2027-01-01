"""Plain YAML descriptions end before comments following YAML line breaks."""
import unittest

import test_source_description


class DescriptionCommentBreaks(unittest.TestCase):
    def setUp(self):
        fixture = test_source_description.SourceDescription()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.cli = fixture.cli

    def test_comment_text_does_not_enter_search(self):
        for br in ("\x85", "\u2028", "\u2029"):
            for prefix in ("", "\n  ", "triage\n  "):
                with self.subTest(br=br, prefix=prefix):
                    value = prefix + "amber" + br + "# note: zircon"
                    found = self.cli(value, "search", "amber")
                    self.assertEqual(found.returncode, 0, found.stderr)
                    self.assertIn("agent-pattern.ci-failure-diagnosis.v1", found.stdout)
                    comment = self.cli(value, "search", "zircon")
                    self.assertEqual((comment.returncode, comment.stdout), (0, ""))

    def test_comments_cannot_turn_boolean_or_null_into_text(self):
        for br in ("\x85", "\u2028", "\u2029"):
            for value in ("false", "\n  Null"):
                with self.subTest(br=br, value=value):
                    invalid = self.cli(value + br + "# zircon", "validate")
                    self.assertEqual(invalid.returncode, 1, invalid.stderr)
                    self.assertIn("SKILL.md description must not be empty", invalid.stderr)

    def test_hash_inside_a_scalar_remains_searchable(self):
        for value in ("amber#zircon", "amber\u00a0#zircon", '"amber\u2028  #zircon"',
                      "|\n  amber\n  #zircon"):
            with self.subTest(value=value):
                found = self.cli(value, "search", "zircon")
                self.assertEqual(found.returncode, 0, found.stderr)
                self.assertIn("agent-pattern.ci-failure-diagnosis.v1", found.stdout)
