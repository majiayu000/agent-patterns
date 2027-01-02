"""An incomplete quoted name must not become an exact folder match."""
import subprocess
import sys
import unittest

import test_source_description


class QuotedNameCompletion(unittest.TestCase):
    def setUp(self):
        self.fixture = test_source_description.SourceDescription()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def run_tool(self, value, *args):
        self.fixture.source.write_text(
            "---\nname: " + value + "\ndescription: amber\n---\n"
            "## Workflow\n## Failure Modes\n## Done When\n",
            encoding="utf-8",
        )
        return subprocess.run(
            [sys.executable, str(self.fixture.tool), *args], capture_output=True, text=True
        )

    def test_partial_double_quote_cannot_supply_exact_name(self):
        name = "ci-failure-diagnosis"
        for value in (
            '"' + name + '\n  nightly"',
            '"' + name + '\n\n  nightly"',
            '"' + name + '\n  "',
            '"' + name + '\n  # literal"',
            '"' + name,
            '"' + name + '""',
        ):
            for command in (("validate",), ("show", name + ".v1")):
                with self.subTest(value=value, command=command):
                    result = self.run_tool(value, *command)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertEqual(result.stdout, "")
                    self.assertIn("SKILL.md name must be " + name, result.stderr)

    def test_complete_inline_names_and_description_search_unchanged(self):
        name = "ci-failure-diagnosis"
        for value in (
            name,
            '"' + name + '"',
            '"' + name + '" # comment',
            "'" + name + "'",
            "'" + name + "' # comment",
            '"ci-failure-\\u0064iagnosis"',
        ):
            with self.subTest(value=value):
                result = self.run_tool(value, "validate")
                self.assertEqual(result.returncode, 0, result.stderr)
                found = self.run_tool(value, "search", "amber")
                self.assertEqual(found.returncode, 0, found.stderr)
                self.assertIn("agent-pattern.ci-failure-diagnosis.v1", found.stdout)


    def test_escaped_multiline_exact_names_and_following_description(self):
        name = "ci-failure-diagnosis"
        escaped = chr(92) + chr(10) + "  "
        for value in (
            '"ci-failure-' + escaped + 'diagnosis"',
            '"ci-' + escaped + 'failure-' + escaped + 'diagnosis" # comment',
            '"ci-failure-diagnos' + escaped + 'is"',
            '"ci-failure-' + chr(92) + 'u0064' + escaped + 'iagnosis"',
        ):
            for command in (("validate",), ("show", name + ".v1")):
                with self.subTest(value=value, command=command):
                    result = self.run_tool(value, *command)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    found = self.run_tool(value, "search", "amber")
                    self.assertEqual(found.returncode, 0, found.stderr)
                    self.assertIn("agent-pattern.ci-failure-diagnosis.v1", found.stdout)

    def test_nonempty_name_cannot_be_fabricated_by_trimming_or_unescaped_breaks(self):
        name = "ci-failure-diagnosis"
        slash, newline = chr(92), chr(10)
        for value in (
            '"ci-failure-' + slash + " " + newline + '  diagnosis"',
            '"ci-failure-' + slash + newline * 2 + '  diagnosis"',
            '"ci-failure-' + slash + newline + '  ' + chr(160) + 'diagnosis"',
            '"ci-failure-' + slash + newline + '  diagnosis' + newline + '  nightly"',
            '"' + name + slash,
            '"ci-failure-' + slash + 'u00' + slash + newline + '  64iagnosis"',
            '"ci-failure-' + slash + 'x6' + slash + newline + '  4iagnosis"',
            '"ci-failure-' + slash + 'U000000' + slash + newline + '  64iagnosis"',
        ):
            with self.subTest(value=value):
                result = self.run_tool(value, "validate")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("SKILL.md name must be " + name, result.stderr)
                found = self.run_tool(value, "search", "amber")
                self.assertEqual(found.returncode, 0, found.stderr)
                self.assertIn("agent-pattern.ci-failure-diagnosis.v1", found.stdout)
