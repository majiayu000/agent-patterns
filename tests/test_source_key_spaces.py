"""Only actual top-level name and description keys supply catalog metadata."""
import subprocess
import sys
import unittest

import test_source_description


class SourceKeySpaces(unittest.TestCase):
    def setUp(self):
        self.fixture = test_source_description.SourceDescription()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def run_tool(self, fields, *args):
        self.fixture.source.write_text(
            "---\n" + fields + "\n---\n## Workflow\n## Failure Modes\n## Done When\n",
            encoding="utf-8",
        )
        return subprocess.run(
            [sys.executable, str(self.fixture.tool), *args], capture_output=True, text=True
        )

    def test_distinct_keys_cannot_supply_missing_metadata(self):
        for space in ("\u00a0", "\u2003", "\u3000"):
            for key in ("name", "description"):
                for other in (space + key, key + space):
                    with self.subTest(other=other):
                        fields = "name: ci-failure-diagnosis\ndescription: zircon"
                        fields = fields.replace(key + ":", other + ":")
                        result = self.run_tool(fields, "validate")
                        self.assertEqual(result.returncode, 1, result.stderr)
                        self.assertIn("SKILL.md " + key, result.stderr)
                        if key == "description":
                            found = self.run_tool(fields, "search", "zircon")
                            self.assertEqual((found.returncode, found.stdout), (0, ""))

    def test_other_keys_do_not_shadow_description(self):
        for key in ("description\u00a0", "\u3000description"):
            with self.subTest(key=key):
                fields = f"name: ci-failure-diagnosis\ndescription: amber\n{key}: zircon"
                found = self.run_tool(fields, "search", "amber")
                self.assertEqual(found.returncode, 0, found.stderr)
                self.assertIn("agent-pattern.ci-failure-diagnosis.v1", found.stdout)
                other = self.run_tool(fields, "search", "zircon")
                self.assertEqual((other.returncode, other.stdout), (0, ""))

    def test_ascii_padding_before_colon_still_works(self):
        for key in ("description", "'description'", '"description"'):
            fields = f"name  : ci-failure-diagnosis\n{key}  : amber"
            self.assertEqual(self.run_tool(fields, "validate").returncode, 0)
            found = self.run_tool(fields, "search", "amber")
            self.assertEqual(found.returncode, 0, found.stderr)
            self.assertIn("agent-pattern.ci-failure-diagnosis.v1", found.stdout)
