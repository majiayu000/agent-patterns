"""Search and validate the source description without running a workflow."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class SourceDescription(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        skills = Path(__file__).resolve().parents[1] / "skills"
        script = Path("agent-patterns/scripts/pattern_tool.py")
        self.tool = root / script
        self.tool.parent.mkdir(parents=True)
        shutil.copyfile(skills / script, self.tool)
        name = "ci-failure-diagnosis"
        manifest = Path(name) / "references/pattern-manifest.json"
        (root / manifest).parent.mkdir(parents=True)
        shutil.copyfile(skills / manifest, root / manifest)
        self.source = root / name / "SKILL.md"

    def cli(self, description, *args):
        text = ("---\nname: ci-failure-diagnosis\ndescription: " + description
                + "\n---\n## Workflow\n## Failure Modes\n## Done When\n")
        self.source.write_text(text, encoding="utf-8")
        return subprocess.run([sys.executable, str(self.tool), *args], capture_output=True, text=True)

    def test_search_uses_block_text_not_the_yaml_marker(self):
        for style in (">", "|", ">-", "|+", "> # folded", "|2-", ">+2"):
            with self.subTest(style=style):
                result = self.cli(style + "\n  Triage amber\n  tickets: zircon", "search", "amber zircon")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("agent-pattern.ci-failure-diagnosis.v1", result.stdout)

    def test_empty_block_is_not_a_description(self):
        result = self.cli(">-\n  \nmetadata:\n  description: nested", "validate")
        self.assertEqual(result.returncode, 1)
        self.assertIn("SKILL.md description must not be empty", result.stderr)

    def test_nested_keys_do_not_overwrite_source_fields(self):
        text = "|-\n  amber\n  name: example\nmetadata:\n  description: zircon"
        self.assertEqual(self.cli(text, "validate").returncode, 0)
        self.assertEqual(self.cli(text, "search", "zircon").stdout, "")

    def test_quoted_metadata_keys_match_plain_keys(self):
        source = ("---\n'name': ci-failure-diagnosis\n"
                  '"description": Compare amber totals\n'
                  "---\n## Workflow\n## Failure Modes\n## Done When\n")
        self.source.write_text(source, encoding="utf-8")
        command = [sys.executable, str(self.tool)]
        result = subprocess.run(command + ["validate"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = subprocess.run(command + ["search", "amber totals"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("agent-pattern.ci-failure-diagnosis.v1", result.stdout)

    def test_one_line_description_still_matches(self):
        result = self.cli('"Check: amber"', "search", "amber")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("agent-pattern.ci-failure-diagnosis.v1", result.stdout)

    def test_search_matches_unicode_case_without_erasing_accents(self):
        description = '"Straße und CAFÉ"'
        for query in ("STRASSE café", "straße CAFÉ"):
            with self.subTest(query=query):
                result = self.cli(description, "search", query)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("agent-pattern.ci-failure-diagnosis.v1", result.stdout)
        self.assertEqual(self.cli(description, "search", "cafe").stdout, "")

    def test_search_folds_canonically_equivalent_greek_marks(self):
        # U+0345 case-folds into a spacing iota, so normalizing only after
        # case-folding changes which letter receives the following accent.
        composed = "\u1fb4"
        reordered = "\u03b1\u0345\u0301"
        ordered = "\u03b1\u0301\u0345"
        for description in (composed, reordered, ordered):
            for query in (composed, reordered, ordered, "\u03ac\u03b9"):
                with self.subTest(description=description, query=query):
                    result = self.cli('"' + description + '"', "search", query)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("agent-pattern.ci-failure-diagnosis.v1", result.stdout)
            self.assertEqual(self.cli('"' + description + '"', "search", "\u03b1\u03af").stdout, "")

    def test_single_quoted_description_decodes_doubled_apostrophe(self):
        result = self.cli("'Check operator''s amber ticket' # note", "search", "operator's amber")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("agent-pattern.ci-failure-diagnosis.v1", result.stdout)
        self.assertEqual(self.cli("'Check operator''s amber ticket' # note", "search", "# note").stdout, "")
        self.assertEqual(self.cli("Check operator's amber ticket", "search", "operator's amber").stdout, result.stdout)

    def test_single_quoted_empty_description_is_not_valid(self):
        result = self.cli("'' # intentionally empty", "validate")
        self.assertEqual(result.returncode, 1)
        self.assertIn("SKILL.md description must not be empty", result.stderr)

    def test_plain_description_ignores_comment_but_keeps_hash_in_word(self):
        description = "Check C# tooling # amber"
        self.assertIn("agent-pattern.ci-failure-diagnosis.v1", self.cli(description, "search", "C# tooling").stdout)
        self.assertEqual(self.cli(description, "search", "amber").stdout, "")
        self.assertIn("agent-pattern.ci-failure-diagnosis.v1", self.cli('"Check # amber"', "search", "amber").stdout)

    def test_plain_description_with_only_comment_is_empty(self):
        result = self.cli("# intentionally empty", "validate")
        self.assertEqual(result.returncode, 1)
        self.assertIn("SKILL.md description must not be empty", result.stderr)

    def test_double_quoted_description_ignores_comment_after_closing_quote(self):
        description = '"Triage # amber" # zircon'
        result = self.cli(description, "search", "# amber")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("agent-pattern.ci-failure-diagnosis.v1", result.stdout)
        self.assertEqual(self.cli(description, "search", "zircon").stdout, "")
        self.assertEqual(self.cli('"Triage # amber"', "search", "# amber").stdout, result.stdout)

    def test_double_quoted_empty_description_with_comment_is_invalid(self):
        result = self.cli('"" # intentionally empty', "validate")
        self.assertEqual(result.returncode, 1)
        self.assertIn("SKILL.md description must not be empty", result.stderr)

    def test_frontmatter_delimiters_accept_trailing_horizontal_space(self):
        source = ("---  \nname: ci-failure-diagnosis\ndescription: Triage amber\n"
                  "---\t \n## Workflow\n## Failure Modes\n## Done When\n")
        self.source.write_text(source, encoding="utf-8")
        for args in (("validate",), ("search", "amber")):
            with self.subTest(args=args):
                result = subprocess.run([sys.executable, str(self.tool), *args],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("agent-pattern.ci-failure-diagnosis.v1" if args[0] == "search" else ": valid", result.stdout)

    def test_source_skill_directory_is_not_read_as_markdown(self):
        self.source.mkdir()
        command = [sys.executable, str(self.tool)]
        result = subprocess.run(command + ["validate"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("source skill must be a file:", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.source.rmdir()
        missing = subprocess.run(command + ["search", "ci-failure"], capture_output=True, text=True)
        self.source.mkdir()
        directory = subprocess.run(command + ["search", "ci-failure"], capture_output=True, text=True)
        self.assertEqual(directory.returncode, 0, directory.stderr)
        self.assertIn("agent-pattern.ci-failure-diagnosis.v1", missing.stdout)
        self.assertEqual(directory.stdout, missing.stdout)

    def test_non_utf8_source_reports_encoding_and_keeps_manifest_search(self):
        self.source.write_bytes(b"Description: caf\xe9\n")
        command = [sys.executable, str(self.tool)]
        for args in (["validate"], ["show", "agent-pattern.ci-failure-diagnosis.v1"]):
            result = subprocess.run(command + args, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("source skill is not valid UTF-8:", result.stderr)
            self.assertIn(str(self.source), result.stderr)
            self.assertNotIn("Traceback", result.stderr)
        result = subprocess.run(command + ["search", "ci-failure"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("agent-pattern.ci-failure-diagnosis.v1", result.stdout)

    def test_quoted_whitespace_is_not_a_description(self):
        for value in ('"   "', "'   ' # intentionally blank"):
            with self.subTest(value=value):
                result = self.cli(value, "validate")
                self.assertEqual(result.returncode, 1)
                self.assertIn("SKILL.md description must not be empty", result.stderr)
        self.assertEqual(self.cli('"  Triage amber  "', "validate").returncode, 0)

    def test_utf8_bom_at_start_of_source_skill_preserves_metadata(self):
        command = [sys.executable, str(self.tool)]
        valid = self.cli('"Triage amber"', "validate")
        self.assertEqual(valid.returncode, 0, valid.stderr)
        plain = subprocess.run(command + ["search", "amber"], capture_output=True, text=True)
        self.assertIn("agent-pattern.ci-failure-diagnosis.v1", plain.stdout)
        self.source.write_bytes(b"\xef\xbb\xbf" + self.source.read_bytes())
        validation = subprocess.run(command + ["validate"], capture_output=True, text=True)
        self.assertEqual(validation.returncode, 0, validation.stderr)
        search = subprocess.run(command + ["search", "amber"], capture_output=True, text=True)
        self.assertEqual((search.returncode, search.stdout), (0, plain.stdout))

    def test_plain_yaml_null_is_not_description_text(self):
        for value in ("null", "Null", "NULL # absent", "~"):
            with self.subTest(value=value):
                result = self.cli(value, "validate")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("SKILL.md description must not be empty", result.stderr)
        self.assertEqual(self.cli('"null"', "validate").returncode, 0)

    def test_double_quoted_description_search_decodes_escaped_quotes(self):
        quoted = self.cli(r'"Check \"amber\" ticket" # note', "search", '"amber"')
        plain = self.cli('Check "amber" ticket', "search", '"amber"')
        self.assertEqual(quoted.returncode, 0, quoted.stderr)
        self.assertIn("agent-pattern.ci-failure-diagnosis.v1", plain.stdout)
        self.assertEqual(quoted.stdout, plain.stdout)

    def test_search_matches_canonically_equivalent_accents(self):
        row = "agent-pattern.ci-failure-diagnosis.v1"
        for description, query in (("Café totals", "CAFE\u0301"), ("Cafe\u0301 totals", "CAFÉ")):
            with self.subTest(description=description, query=query):
                result = self.cli(description, "search", query)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(row, result.stdout)
        self.assertEqual(self.cli("Café totals", "search", "cafe").stdout, "")

    def test_unicode_separators_inside_description_remain_searchable(self):
        for separator in ("\u2028", "\u2029", "\x85"):
            with self.subTest(separator=separator):
                result = self.cli(f"Triage{separator}amber", "search", "amber")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("agent-pattern.ci-failure-diagnosis.v1", result.stdout)

    def test_double_quoted_escaped_whitespace_is_not_description_text(self):
        for description in (r'"\t"', r'"\n\r"', r'"\t \n"'):
            with self.subTest(description=description):
                result = self.cli(description, "validate")
                self.assertEqual(result.returncode, 1, "escaped whitespace counted as description text")
                self.assertIn("SKILL.md description must not be empty", result.stderr)
        self.assertEqual(self.cli(r'"Triage\tamber"', "validate").returncode, 0)
        self.assertIn("agent-pattern.ci-failure-diagnosis.v1",
                      self.cli(r'"Triage\tamber"', "search", "amber").stdout)
        self.assertEqual(self.cli(r'"\\"', "validate").returncode, 0)

    def test_double_quoted_unicode_escape_search_matches_literal_text(self):
        literal = self.cli('Café 🌲', 'search', 'CAFÉ 🌲')
        self.assertEqual(literal.returncode, 0, literal.stderr)
        self.assertIn('agent-pattern.ci-failure-diagnosis.v1', literal.stdout)
        for value in (r'"Caf\xE9 \U0001F332"', r'"Caf\u00e9 🌲"'):
            with self.subTest(value=value):
                result = self.cli(value, 'search', 'CAFÉ 🌲')
                self.assertEqual((result.returncode, result.stdout), (0, literal.stdout))

    def test_double_quoted_unicode_escapes_preserve_literal_backslashes(self):
        result = self.cli(r'"Marker \\u00e9"', 'search', r'\u00e9')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('agent-pattern.ci-failure-diagnosis.v1', result.stdout)
        self.assertEqual(self.cli(r'"Marker \\u00e9"', 'search', 'é').stdout, '')
        self.assertEqual(self.cli(r"'Marker \u00e9'", 'search', 'é').stdout, '')

    def test_double_quoted_unicode_escape_whitespace_and_invalid_scalar(self):
        result = self.cli(r'"\u0020\x09"', 'validate')
        self.assertEqual(result.returncode, 1)
        self.assertIn('SKILL.md description must not be empty', result.stderr)
        for value in (r'\uD800', r'\U00110000', r'\u00zz'):
            with self.subTest(value=value):
                # Keep unsupported or malformed escapes literal for the lightweight index.
                result = self.cli(f'"Marker {value}"', 'search', value)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('agent-pattern.ci-failure-diagnosis.v1', result.stdout)

    def test_multiline_plain_description_indexes_continuations(self):
        row = "agent-pattern.ci-failure-diagnosis.v1"
        descriptions = (
            "Triage amber\n  compare zircon",
            "Triage amber\n\n  compare zircon",
            "Triage amber\n    compare zircon C# tooling # ignored",
            "null\n  compare zircon",
        )
        for description in descriptions:
            with self.subTest(description=description):
                result = self.cli(description, "search", "zircon")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(row, result.stdout)
                self.assertEqual(self.cli(description, "validate").returncode, 0)
                self.assertEqual(self.cli(description, "search", "ignored").stdout, "")

    def test_plain_description_does_not_absorb_next_metadata(self):
        description = "Triage amber\n  C# tooling\nmetadata:\n  description: zircon"
        row = "agent-pattern.ci-failure-diagnosis.v1"
        result = self.cli(description, "search", "C# tooling")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(row, result.stdout)
        self.assertEqual(self.cli(description, "search", "zircon").stdout, "")
        for value in ("null # absent", "# absent", "null\nmetadata:\n  description: zircon"):
            with self.subTest(value=value):
                result = self.cli(value, "validate")
                self.assertEqual(result.returncode, 1)
                self.assertIn("SKILL.md description must not be empty", result.stderr)

    def test_yaml_named_whitespace_escapes_are_not_description_text(self):
        for value in (r'"\_"', r'"\N\L\P"', r'"\v\f"'):
            with self.subTest(value=value):
                result = self.cli(value, "validate")
                self.assertEqual(result.returncode, 1)
                self.assertIn("SKILL.md description must not be empty", result.stderr)

    def test_yaml_named_escapes_match_literal_search_and_keep_backslashes(self):
        row = "agent-pattern.ci-failure-diagnosis.v1"
        literal = self.cli("Compare amber/zircon", "search", "amber/zircon")
        self.assertIn(row, literal.stdout)
        escaped = self.cli(r'"Compare amber\/zircon" # note', "search", "amber/zircon")
        self.assertEqual((escaped.returncode, escaped.stdout), (0, literal.stdout))
        for spelling, character in ((r'\_', "\u00a0"), (r'\N', "\x85"),
                                    (r'\L', "\u2028"), (r'\P', "\u2029")):
            with self.subTest(spelling=spelling):
                escaped = self.cli(f'"amber{spelling}zircon"', "search", "amber zircon")
                plain = self.cli(f'"amber{character}zircon"', "search", "amber zircon")
                self.assertEqual(escaped.stdout, plain.stdout)
                self.assertIn(row, escaped.stdout)
        self.assertEqual(self.cli(r'"Compare amber\\/zircon"', "search", "amber/zircon").stdout, "")
        self.assertIn(row, self.cli(r'"Compare amber\\/zircon"', "search", r"amber\/zircon").stdout)

    def test_plain_description_on_following_indented_line(self):
        row = "agent-pattern.ci-failure-diagnosis.v1"
        for value in (
            "\n  Triage zircon",
            "# note\n  Triage zircon",
            "\n  # comment\n\n  Triage zircon\n  compare amber",
            "\n  Triage zircon # ignored",
        ):
            with self.subTest(value=value):
                result = self.cli(value, "search", "zircon")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(row, result.stdout)
                self.assertEqual(self.cli(value, "validate").returncode, 0)
                self.assertEqual(self.cli(value, "search", "ignored").stdout, "")

    def test_deferred_plain_description_leaves_non_scalars_and_null_alone(self):
        for value in (
            "\n  null",
            "\n  ~ # absent",
            "\nmetadata:\n  description: zircon",
            "\n  nested: zircon",
            "\n  - zircon",
        ):
            with self.subTest(value=value):
                self.assertEqual(self.cli(value, "search", "zircon").stdout, "")
                self.assertEqual(self.cli(value, "validate").returncode, 1)

    def test_multiline_single_quoted_description(self):
        row = "agent-pattern.ci-failure-diagnosis.v1"
        descriptions = (
            "'Compare amber\n  zircon'",
            "'Compare amber\n\n  zircon' # outside",
            "'Compare amber\n  zircon # inside'",
            "'Compare operator''s amber\n  zircon'",
        )
        for description in descriptions:
            with self.subTest(description=description):
                result = self.cli(description, "search", "amber zircon")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(row, result.stdout)
                self.assertEqual(self.cli(description, "validate").returncode, 0)
                self.assertEqual(self.cli(description, "search", "outside").stdout, "")
        self.assertIn(row, self.cli(descriptions[2], "search", "# inside").stdout)
        self.assertIn(row, self.cli(descriptions[3], "search", "operator's amber").stdout)

    def test_multiline_single_quoted_blank_and_following_metadata(self):
        self.assertEqual(self.cli("'\n  ' # blank", "validate").returncode, 1)
        self.assertEqual(self.cli("'Compare amber\n  zircon'\nmetadata:\n  description: hidden",
                                  "search", "hidden").stdout, "")
        self.assertEqual(self.cli("'Compare amber\nmetadata:\n  description: hidden",
                                  "search", "hidden").stdout, "")

    def test_multiline_double_quoted_description(self):
        row = "agent-pattern.ci-failure-diagnosis.v1"
        for description, query in (
            ('"Compare amber\n  zircon"', "amber zircon"),
            ('"Compare amber\n\n  zircon" # outside', "amber zircon"),
            ('"Compare amber\\\n  zircon"', "amberzircon"),
            ('"Compare amber\n  zircon # inside"', "# inside"),
            ('"Compare \\"amber\\"\n  zircon"', '"amber" zircon'),
        ):
            with self.subTest(description=description):
                self.assertIn(row, self.cli(description, "search", query).stdout)
                self.assertEqual(self.cli(description, "validate").returncode, 0)
                self.assertEqual(self.cli(description, "search", "outside").stdout, "")

    def test_escaped_horizontal_blank_does_not_join_search_words(self):
        row = "agent-pattern.ci-failure-diagnosis.v1"
        for prefix in ('"amber', '\n  "amber', '"Compare\n  amber'):
            for padding in (" ", "   ", "\t"):
                description = prefix + "\\" + padding + '\n  zircon"'
                with self.subTest(description=description):
                    result = self.cli(description, "search", "amberzircon")
                    self.assertEqual((result.returncode, result.stdout), (0, ""))
                    self.assertIn(row, self.cli(description, "search", "amber zircon").stdout)
            # Only a backslash immediately before the physical break joins words.
            self.assertIn(row, self.cli(prefix + '\\\n  zircon"', "search", "amberzircon").stdout)

    def test_multiline_double_quoted_blank_and_metadata(self):
        self.assertEqual(self.cli('"\n  " # blank', "validate").returncode, 1)
        for description in (
            '"Compare amber\n  zircon"\nmetadata:\n  description: hidden',
            '"Compare amber\nmetadata:\n  description: hidden',
        ):
            self.assertEqual(self.cli(description, "search", "hidden").stdout, "")

    def test_deferred_quoted_description(self):
        row = "agent-pattern.ci-failure-diagnosis.v1"
        for description, query in (
            ("\n  'Compare amber zircon' # outside", "amber zircon"),
            ('# note\n  "Compare amber zircon"', "amber zircon"),
            ("\n  # note\n\n  'Compare operator''s amber\n  zircon'", "operator's amber zircon"),
            ('\n  "Compare amber\\\n  zircon"', "amberzircon"),
            ('\n  "Compare amber # zircon"', "# zircon"),
        ):
            with self.subTest(description=description):
                self.assertIn(row, self.cli(description, "search", query).stdout)
                self.assertEqual(self.cli(description, "validate").returncode, 0)
                self.assertEqual(self.cli(description, "search", "outside").stdout, "")

    def test_deferred_quoted_blank_and_following_metadata(self):
        for description in ("\n  ''", '\n  ""', '\n  "\\n\\t"'):
            with self.subTest(description=description):
                self.assertEqual(self.cli(description, "validate").returncode, 1)
        self.assertEqual(self.cli("\n  'Compare amber'\nmetadata:\n  description: hidden",
                                  "search", "hidden").stdout, "")
        self.assertEqual(self.cli("\n  - 'Compare amber'", "search", "amber").stdout, "")

    def test_deferred_block_description(self):
        row = "agent-pattern.ci-failure-diagnosis.v1"
        for description in (
            "\n  >\n    Compare amber\n    zircon",
            "# note\n  |-\n    Compare amber\n    zircon",
            "\n  # note\n\n  >+ # folded\n    Compare amber\n    zircon",
            "\n  |2-\n    Compare amber\n    zircon",
        ):
            with self.subTest(description=description):
                self.assertIn(row, self.cli(description, "search", "amber zircon").stdout)
                self.assertEqual(self.cli(description, "validate").returncode, 0)
                self.assertEqual(self.cli(description, "search", "folded").stdout, "")

    def test_deferred_block_blank_and_following_metadata(self):
        for description in (
            "\n  >-\n    \nmetadata:\n  description: hidden",
            "# note\n  | # empty\nmetadata:\n  description: hidden",
        ):
            with self.subTest(description=description):
                self.assertEqual(self.cli(description, "validate").returncode, 1)
                self.assertEqual(self.cli(description, "search", "hidden").stdout, "")
        self.assertEqual(self.cli("\n  >\n    Compare amber\nmetadata:\n  description: hidden",
                                  "search", "hidden").stdout, "")

    def test_inline_flow_collections_are_not_scalar_descriptions(self):
        row = "agent-pattern.ci-failure-diagnosis.v1"
        for description in ("[zircon]", "{example: zircon}",
                            "[\n  zircon, amber\n  ]",
                            "{\n  example: zircon\n  } # note"):
            with self.subTest(description=description):
                self.assertEqual(self.cli(description, "search", "zircon").stdout, "")
                result = self.cli(description, "validate")
                self.assertEqual(result.returncode, 1)
                self.assertIn("SKILL.md description must not be empty", result.stderr)
        for description in ("'[zircon]'", '"{example: zircon}"', "Discuss [zircon]",
                            "|\n  [zircon]"):
            with self.subTest(description=description):
                self.assertIn(row, self.cli(description, "search", "zircon").stdout)
                self.assertEqual(self.cli(description, "validate").returncode, 0)

    def test_block_description_respects_content_indentation(self):
        row = "agent-pattern.ci-failure-diagnosis.v1"
        for header, body in (("|", "  amber\n # zircon"),
                             ("|2-", "  amber\n # zircon"),
                             ("\n  >", "    amber\n  # zircon")):
            with self.subTest(header=header):
                value = header + "\n" + body + "\nmetadata: example"
                self.assertIn(row, self.cli(value, "search", "amber").stdout)
                self.assertEqual(self.cli(value, "search", "zircon").stdout, "")
                self.assertEqual(self.cli(value, "validate").returncode, 0)
        # A same-indent hash is literal content in a block scalar.
        self.assertIn(row, self.cli("|2\n  amber\n  # zircon", "search", "zircon").stdout)
        # Explicit indentation can leave a comment-only block empty.
        empty = self.cli("|2\n # zircon", "validate")
        self.assertEqual(empty.returncode, 1)
        self.assertIn("SKILL.md description must not be empty", empty.stderr)

    def test_plain_boolean_descriptions_are_not_strings(self):
        row = "agent-pattern.ci-failure-diagnosis.v1"
        for description in ("true", "False # note", "TRUE", "yes", "No", "ON", "off",
                            "\n  false"):
            with self.subTest(description=description):
                result = self.cli(description, "validate")
                self.assertEqual(result.returncode, 1)
                self.assertIn("SKILL.md description must not be empty", result.stderr)
        for description, query in (("'false'", "false"), ('"true"', "true"),
                                   ("|\n  false", "false"), ("false positives", "false positives"),
                                   ("true\n  examples", "true examples"), ("tRuE", "true")):
            with self.subTest(description=description):
                self.assertEqual(self.cli(description, "validate").returncode, 0)
                self.assertIn(row, self.cli(description, "search", query).stdout)

    def test_plain_numeric_descriptions_are_not_strings(self):
        # PyYAML 6.0.3 (the pinned skill validator) resolves these plain
        # YAML 1.1 values to integers or floats, not descriptions.
        numeric = ("0", "42 # note", "-12", "+1_000", "0755", "0b101",
                   "0xFF", "1:20", "1.0", ".25", "2.e+3", "1:20.5",
                   "-.inf", ".NaN", "\n  42")
        for description in numeric:
            with self.subTest(description=description):
                result = self.cli(description, "validate")
                self.assertEqual(result.returncode, 1)
                self.assertIn("SKILL.md description must not be empty", result.stderr)
        row = "agent-pattern.ci-failure-diagnosis.v1"
        for description, query in (
            ("'42'", "42"), ('"1.0"', "1.0"), ("|\n  42", "42"),
            ("42 examples", "42 examples"), ("42\n  examples", "42 examples"),
            ("08", "08"), ("1e3", "1e3"), ("1.0e3", "1.0e3"),
            ("0o755", "0o755"), ("-.25", "-.25"), (".nAn", ".nan"),
        ):
            with self.subTest(description=description):
                self.assertEqual(self.cli(description, "validate").returncode, 0)
                actual = self.cli(description, "search", "--", query)
                self.assertEqual(actual.returncode, 0, actual.stderr)
                self.assertIn(row, actual.stdout)
        # Search must not index a non-string numeric value either.
        self.assertEqual(self.cli("1234567890", "search", "1234567890").stdout, "")

    def test_numeric_lookalikes_with_literal_yaml_whitespace_are_strings(self):
        row = "agent-pattern.ci-failure-diagnosis.v1"
        # These are ordinary YAML scalar characters, not YAML whitespace.
        # Python str.strip() removes them, but the pinned PyYAML resolver
        # must see the original token before distinguishing numbers.
        for ch in ("\u00a0", "\u2003", "\u202f", "\u3000", "\u2009"):
            for description in (
                f"{ch}42", f"42{ch}", f"42{ch} # comment",
                f"\n  42{ch}", f"\n  {ch}42",
                f"42\n  {ch}", f"\n  {ch}\n  42",
                f"42\n  {ch}# literal",
            ):
                with self.subTest(description=description):
                    self.assertEqual(self.cli(description, "validate").returncode, 0)
                    self.assertIn(row, self.cli(description, "search", "42").stdout)
        # NEL, LS and PS really are YAML line breaks. Do not treat them as
        # non-whitespace scalar content just because they are non-ASCII.
        for br in ("\x85", "\u2028", "\u2029"):
            for description in (f"42{br}", f"42{br} # comment", f"42{br}# comment", f"\n  42{br}",
                                f"42\n  {br}"):
                with self.subTest(description=description):
                    self.assertEqual(self.cli(description, "validate").returncode, 1)

    def test_plain_yaml_timestamps_are_not_description_strings(self):
        # The pinned PyYAML validator's date and datetime resolvers return
        # non-string values, just as for implicit numeric scalars.
        row = "agent-pattern.ci-failure-diagnosis.v1"
        for description in (
            "2026-12-26", "2026-12-26 # note", "\n  2026-12-26",
            "# note\n  2026-12-26", "2026-12-26T12:34:56Z",
            "2026-1-2t3:04:05.123-08:00", "2026-12-26 12:34:56 +8",
            "2026-12-26\n  12:34:56Z", "2026-12-26 12:34:56\n  +08:00",
            "2026-12-26\x85  12:34:56Z", "2026-12-26T12:34:56Z\u2028",
        ):
            with self.subTest(description=description):
                result = self.cli(description, "validate")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("SKILL.md description must not be empty", result.stderr)
                self.assertEqual(self.cli(description, "search", "2026-").stdout, "")
        for description, query in (
            ("'2026-12-26'", "2026-12-26"),
            ('"2026-12-26T12:34:56Z"', "2026-12-26T12:34:56Z"),
            ("|\n  2026-12-26", "2026-12-26"),
            ("2026-1-2", "2026-1-2"),
            ("2026-12-26 examples", "2026-12-26 examples"),
            ("2026-12-26\n  examples", "2026-12-26 examples"),
            ("2026-12-26\n\n  12:34:56Z", "2026-12-26 12:34:56Z"),
            ("2026-12-26\u2028\n  12:34:56Z", "2026-12-26 12:34:56Z"),
            ("2026-12-26\n  \u2028  12:34:56Z", "2026-12-26 12:34:56Z"),
            ("2026-12-26\n  \x85  12:34:56Z", "2026-12-26 12:34:56Z"),
            ("2026-12-26\u2029  12:34:56Z", "2026-12-26 12:34:56Z"),
            ("2026-12-26\u00a0", "2026-12-26"),
            ("\u20032026-12-26", "2026-12-26"),
            ("2026-12-26\n  \u00a0", "2026-12-26"),
            ("2026-12-26\u00a0 12:34:56Z", "2026-12-26 12:34:56Z"),
            ("2026-12-26\n  \u00a012:34:56Z", "2026-12-26 12:34:56Z"),
        ):
            with self.subTest(description=description):
                self.assertEqual(self.cli(description, "validate").returncode, 0)
                self.assertIn(row, self.cli(description, "search", query).stdout)
