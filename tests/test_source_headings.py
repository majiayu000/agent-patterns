"""Validate the skill's own headings, not examples in a Markdown template."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class SourceHeadings(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        skills = Path(__file__).resolve().parents[1] / "skills"
        script = Path("agent-patterns/scripts/pattern_tool.py")
        self.tool = root / script
        self.tool.parent.mkdir(parents=True)
        shutil.copyfile(skills / script, self.tool)
        name = "skill-lifeguard"
        manifest = Path(name) / "references/pattern-manifest.json"
        (root / manifest).parent.mkdir(parents=True)
        shutil.copyfile(skills / manifest, root / manifest)
        self.source = root / name / "SKILL.md"
        self.original = (skills / name / "SKILL.md").read_text(encoding="utf-8")

    def check(self, text, *args):
        self.source.write_text(text, encoding="utf-8")
        return subprocess.run([sys.executable, str(self.tool), *args], capture_output=True, text=True)

    def test_embedded_template_cannot_replace_the_real_done_when(self):
        # The shipped skill contains both an example and its own qualified heading.
        text = self.original.replace("## Done When (for this meta-skill itself)", "## Outcomes")
        self.assertIn("## Done When\n", text)
        for args in (("validate",), ("show", "skill-lifeguard.v1")):
            with self.subTest(args=args):
                result = self.check(text, *args)
                self.assertEqual(result.returncode, 1)
                self.assertIn("missing required section: ## Done When", result.stderr)

    def test_only_real_level_two_headings_count(self):
        for example in ("~~~markdown\n## Workflow\n~~~", "````\n```\n## Workflow\n````",
                        "### Workflow", "    ## Workflow", "See ## Workflow", "## Workflows"):
            with self.subTest(example=example):
                text = self.original.replace("## Workflow (When Using This Pattern)", example)
                result = self.check(text, "validate")
                self.assertEqual(result.returncode, 1)
                self.assertIn("missing required section: ## Workflow", result.stderr)

    def test_qualified_headings_and_fences_with_longer_closers(self):
        text = self.original.replace("## Workflow (When Using This Pattern)",
                                     "~~~text\nExample\n~~~~\n  ##   Workflow (details)")
        inline = self.original.replace("## Failure Modes", "```sample```\n## Failure Modes")
        for source in (self.original, text, inline):
            result = self.check(source, "validate")
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_unicode_separators_do_not_start_markdown_headings(self):
        for separator in ("\u2028", "\u2029", "\x85"):
            with self.subTest(separator=separator):
                example = f"Inline text{separator}## Workflow"
                text = self.original.replace("## Workflow (When Using This Pattern)", example)
                result = self.check(text, "validate")
                self.assertEqual(result.returncode, 1)
                self.assertIn("missing required section: ## Workflow", result.stderr)

    def test_html_comment_blocks_cannot_supply_required_headings(self):
        for example in ("<!--\n## Workflow\n-->", "  <!-- template\n## Workflow\n  -->",
                        "<!--\n## Workflow"):
            text = self.original.replace("## Workflow (When Using This Pattern)", example)
            for args in (("validate",), ("show", "skill-lifeguard.v1")):
                with self.subTest(example=example, args=args):
                    result = self.check(text, *args)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("missing required section: ## Workflow", result.stderr)

    def test_comment_endings_and_fenced_comment_examples_preserve_real_headings(self):
        for example in ("<!-- template -->\n## Workflow",
                        "<!-- template\n## Workflow hidden\n-->\n## Workflow",
                        "<!--\n```html\n-->\n## Workflow",
                        "```html\n<!--\n```\n## Workflow"):
            with self.subTest(example=example):
                text = self.original.replace("## Workflow (When Using This Pattern)", example)
                result = self.check(text, "validate")
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_preformatted_examples_do_not_supply_workflow_heading(self):
        for example in ("<pre>\n## Workflow\n</pre>",
                        '  <PRE class="example">\n## Workflow\n</PRE>',
                        "<pre>\n## Workflow"):
            with self.subTest(example=example):
                source = self.original.replace("## Workflow (When Using This Pattern)", example)
                result = self.check(source, "validate")
                self.assertEqual(result.returncode, 1)
                self.assertIn("missing required section: ## Workflow", result.stderr)

    def test_preformatted_examples_preserve_following_workflow_heading(self):
        for example in ("<pre>example</pre>\n## Workflow",
                        "<PRE>\nexample\n</PRE>\n## Workflow",
                        "```html\n<pre>\n```\n## Workflow"):
            with self.subTest(example=example):
                source = self.original.replace("## Workflow (When Using This Pattern)", example)
                result = self.check(source, "validate")
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_raw_html_examples_cannot_supply_required_headings(self):
        # CommonMark treats these elements like preformatted HTML: blank
        # lines do not end the raw block, and another tag cannot close it.
        for name in ("textarea", "style", "script"):
            for block in (
                f"<{name}>\n## Workflow\n</{name}>",
                f'  <{name.upper()} class="example">\n\n## Workflow\n</{name.upper()}>',
                f"<{name}>\n</pre>\n## Workflow\n</{name}>",
                f"<{name}>\n## Workflow",
            ):
                with self.subTest(block=block):
                    source = self.original.replace("## Workflow (When Using This Pattern)", block)
                    result = self.check(source, "validate")
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("missing required section: ## Workflow", result.stderr)

    def test_raw_html_examples_preserve_following_real_headings(self):
        for name in ("textarea", "style", "script"):
            for block in (
                f"<{name}>example</{name}>\n## Workflow",
                f"<{name.upper()}>\nexample\n</{name}>\n## Workflow",
                f"```html\n<{name}>\n```\n## Workflow",
                f"<{name}example>\n\n## Workflow",
                f"<!-- <{name}> -->\n## Workflow",
            ):
                with self.subTest(block=block):
                    source = self.original.replace("## Workflow (When Using This Pattern)", block)
                    result = self.check(source, "validate")
                    self.assertEqual(result.returncode, 0, result.stderr)

    def test_raw_html_tags_use_ascii_case_matching(self):
        # These Unicode lookalikes are not CommonMark HTML tag names.
        for tag in ("ſcript", "scrİpt", "ſtyle", "ſcrİpt"):
            source = self.original.replace(
                "## Workflow (When Using This Pattern)", f"<{tag}>\n\n## Workflow"
            )
            with self.subTest(tag=tag):
                self.assertEqual(self.check(source, "validate").returncode, 0)
        for opening, bad_close in (("script", "ſcript"), ("script", "scrİpt"), ("style", "ſtyle")):
            source = self.original.replace(
                "## Workflow (When Using This Pattern)",
                f"<{opening}>\n</{bad_close}>\n## Workflow\n</{opening}>",
            )
            with self.subTest(bad_close=bad_close):
                result = self.check(source, "validate")
                self.assertEqual(result.returncode, 1)
                self.assertIn("missing required section: ## Workflow", result.stderr)

    def test_terminator_delimited_html_blocks_cannot_supply_required_headings(self):
        # CommonMark 0.31.2 HTML block types 3, 4, and 5 keep their
        # contents raw across blank lines until their own closing marker.
        for opening, ending, unrelated in (
            ("<?example", "?>", "-->"),
            ("<!DOCTYPE example", ">", "??"),
            ("<![CDATA[", "]]>", "?>"),
        ):
            for block in (
                f"{opening}\n## Workflow\n{ending}",
                f"  {opening}\n\n## Workflow\n{ending}",
                f"{opening}\n{unrelated}\n## Workflow\n{ending}",
                f"{opening}\n## Workflow",
            ):
                for args in (("validate",), ("show", "skill-lifeguard.v1")):
                    with self.subTest(block=block, args=args):
                        text = self.original.replace("## Workflow (When Using This Pattern)", block)
                        result = self.check(text, *args)
                        self.assertEqual(result.returncode, 1, result.stdout)
                        self.assertIn("missing required section: ## Workflow", result.stderr)
                        self.assertEqual(result.stdout, "")

    def test_terminator_delimited_html_preserves_real_headings(self):
        for opening, ending in (("<?example", "?>"), ("<!doctype example", ">"),
                                ("<![CDATA[", "]]>")):
            for block in (
                f"{opening} text{ending}\n## Workflow",
                f"{opening}\n<!-- raw content\n{ending}\n## Workflow",
                f"~~~markdown\n{opening}\n~~~\n## Workflow",
            ):
                with self.subTest(block=block):
                    text = self.original.replace("## Workflow (When Using This Pattern)", block)
                    result = self.check(text, "validate")
                    self.assertEqual(result.returncode, 0, result.stderr)

        # XML-like lookalikes that do not start these CommonMark block
        # types must not consume a following real heading.
        for opening in ("<![cdata[", "<!9", "<!ß", "    <?example",
                        "Inline <?example"):
            with self.subTest(opening=opening):
                text = self.original.replace("## Workflow (When Using This Pattern)",
                                             f"{opening}\n## Workflow")
                result = self.check(text, "validate")
                self.assertEqual(result.returncode, 0, result.stderr)


    def test_blank_line_delimited_html_blocks_cannot_supply_required_headings(self):
        # CommonMark 0.31.2 type 6: tags including closing and partial
        # tags begin a raw block, ending before the first blank line.
        for block in (
            "<details>\n## Workflow\n</details>",
            '<DIV class="example">\n## Workflow\n</DIV>',
            "</table>\n## Workflow",
            '<div class="partial"\n## Workflow',
            "<hr/>\n## Workflow",
            "   <section\n## Workflow",
            "<div>\n</div>\n## Workflow",
            "<div>\n\u00a0\n## Workflow",
            "<div>\n<pre>\n## Workflow",
        ):
            for args in (("validate",), ("show", "skill-lifeguard.v1")):
                with self.subTest(block=block, args=args):
                    text = self.original.replace("## Workflow (When Using This Pattern)", block)
                    result = self.check(text, *args)
                    self.assertEqual(result.returncode, 1, result.stdout)
                    self.assertIn("missing required section: ## Workflow", result.stderr)
                    self.assertEqual(result.stdout, "")

    def test_blank_line_delimited_html_resumes_without_nested_fence_or_raw_state(self):
        for block in (
            "<details>\n## Workflow example\n</details>\n\n## Workflow",
            "<div>\n<pre>\n\n## Workflow",
            "<table>\n```markdown\n \t\n## Workflow",
            "<div>\n<!--\n\n## Workflow",
            "<div>example</div>\n\n## Workflow",
            "```html\n<div>\n```\n## Workflow",
            "<detailsexample>inline text\n## Workflow",
            "<ſection>inline text\n## Workflow",
            "    <div>\n## Workflow",
            "Inline <div>\n## Workflow",
        ):
            with self.subTest(block=block):
                text = self.original.replace("## Workflow (When Using This Pattern)", block)
                result = self.check(text, "validate")
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_large_mixed_line_endings_preserve_block_state(self):
        # Ordinary documentation with many lines should not change how the
        # parser resets blank-delimited HTML and ignores fenced examples.
        replacement = (
            "## Workflow\r\n"
            + "Detailed documentation line.\r\n" * 20000
            + "<details>\r## Failure Modes\n</details>\r\n\r"
            + "~~~markdown\n## Done When\r\n~~~\n"
        )
        source = self.original.replace("## Workflow (When Using This Pattern)", replacement)
        valid = self.check(source, "validate")
        self.assertEqual(valid.returncode, 0, valid.stderr)
        # Remove the genuine heading, leaving only the example within HTML.
        hidden = source.replace("\n## Failure Modes\n", "\n## Other\n")
        result = self.check(hidden, "validate")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("missing required section: ## Failure Modes", result.stderr)
