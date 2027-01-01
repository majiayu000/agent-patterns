"""Do not expose YAML punctuation by stripping literal scalar characters."""
import unittest

import test_source_description


class DescriptionLeadingSpaces(unittest.TestCase):
    def setUp(self):
        fixture = test_source_description.SourceDescription()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.cli = fixture.cli

    def test_unicode_spaces_keep_hash_and_brackets_literal(self):
        for space in ("\u00a0", "\u3000"):
            for prefix, token in (("", "#amber"), ("\n  ", "#amber"),
                                  ("triage\n  ", "#amber"), ("", "[amber]"),
                                  ("\n  ", "[amber]")):
                with self.subTest(space=space, prefix=prefix, token=token):
                    description = prefix + space + token + " # zircon"
                    valid = self.cli(description, "validate")
                    found = self.cli(description, "search", token)
                    self.assertEqual(valid.returncode, 0, valid.stderr)
                    self.assertEqual(found.returncode, 0, found.stderr)
                    self.assertIn("agent-pattern.ci-failure-diagnosis.v1", found.stdout)
                    comment = self.cli(description, "search", "zircon")
                    self.assertEqual((comment.returncode, comment.stdout), (0, ""))

    def test_yaml_spaces_still_allow_comments_and_flow_collections(self):
        for description in ("  #amber", "\n  #amber", "  [amber]", "\n  [amber]"):
            with self.subTest(description=description):
                invalid = self.cli(description, "validate")
                self.assertEqual(invalid.returncode, 1, invalid.stderr)
                self.assertIn("SKILL.md description must not be empty", invalid.stderr)
                found = self.cli(description, "search", "amber")
                self.assertEqual((found.returncode, found.stdout), (0, ""))
