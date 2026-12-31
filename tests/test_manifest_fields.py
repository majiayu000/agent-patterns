"""Exercise the installed catalog helper with a private, synthetic manifest edit."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class ManifestFields(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        skills = Path(__file__).resolve().parents[1] / "skills"
        self.tool = root / "agent-patterns/scripts/pattern_tool.py"
        self.tool.parent.mkdir(parents=True)
        shutil.copyfile(skills / "agent-patterns/scripts/pattern_tool.py", self.tool)
        skill = "skill-lifeguard"
        self.manifest = root / skill / "references/pattern-manifest.json"
        self.manifest.parent.mkdir(parents=True)
        shutil.copyfile(skills / skill / "SKILL.md", root / skill / "SKILL.md")
        self.valid = json.loads((skills / skill / "references/pattern-manifest.json").read_text(encoding="utf-8"))

    def cli(self, manifest, *args):
        self.manifest.write_text(json.dumps(manifest), encoding="utf-8")
        return subprocess.run([sys.executable, str(self.tool), *args], capture_output=True, text=True)

    def test_schema_invalid_metadata_fails_with_field_name(self):
        for key, value in (
            ("tags", "review"), ("tags", ["review", 2]), ("capabilities", []),
            ("capabilities", None), ("title", ""), ("summary", {}), ("category", 2),
            ("id", "agent-pattern.no-version"), ("id", ["wrong"]), ("maturity", []),
            ("risk_level", {}), ("requires_human_gate", 1), ("unlisted", True),
        ):
            with self.subTest(field=key, value=value):
                result = self.cli({**self.valid, key: value}, "validate")
                self.assertEqual(result.returncode, 1)
                self.assertIn(key, result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_blank_metadata_is_not_valid_catalog_content(self):
        for key, value in (
            ("title", "   "), ("summary", "\t "), ("category", "  "),
            ("tags", ["review", " "]), ("capabilities", [""]),
        ):
            with self.subTest(field=key):
                manifest = {**self.valid, key: value}
                for command in ("validate", "list"):
                    result = self.cli(manifest, command)
                    self.assertEqual(result.returncode, 1, result.stdout)
                    self.assertIn(key, result.stderr)
                    self.assertEqual(result.stdout, "")

    def test_bad_index_never_produces_a_row_or_traceback(self):
        for args in (("list",), ("search", "skill"), ("show", "skill-lifeguard.v1")):
            with self.subTest(command=args):
                result = self.cli(dict(self.valid, tags=[None]), *args)
                self.assertEqual(result.returncode, 1)
                self.assertIn("tags", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(result.stdout, "")

    def test_wrong_skill_folder_does_not_publish_a_misleading_catalog_row(self):
        # A copied manifest can retain its old skill name while its location
        # has already changed. The index must not point readers at the other skill.
        skills = Path(__file__).resolve().parents[1] / "skills"
        other = self.manifest.parents[2] / "ci-failure-diagnosis"
        (other / "references").mkdir(parents=True)
        shutil.copyfile(skills / other.name / "SKILL.md", other / "SKILL.md")
        shutil.copyfile(skills / other.name / "references/pattern-manifest.json",
                        other / "references/pattern-manifest.json")

        manifest = dict(self.valid, skill=other.name, tags=["folder-fixture"])
        for args in (("list",), ("search", "folder-fixture"),
                     ("show", self.valid["id"])):
            with self.subTest(command=args):
                result = self.cli(manifest, *args)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertEqual(result.stdout, "")
                self.assertIn(str(self.manifest), result.stderr)
                self.assertIn("skill field must match folder name: skill-lifeguard", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

        invalid = self.cli(manifest, "validate")
        self.assertEqual(invalid.returncode, 1)
        self.assertIn("skill field must match folder name: skill-lifeguard", invalid.stderr)
        for args in (("list",), ("search", "folder-fixture"),
                     ("show", self.valid["id"]), ("validate",)):
            with self.subTest(control=args):
                valid = self.cli(dict(manifest, skill=self.valid["skill"]), *args)
                self.assertEqual(valid.returncode, 0, valid.stderr)
                if args[0] != "validate":
                    self.assertIn(self.valid["id"], valid.stdout)

    def test_valid_search_and_boolean_false(self):
        manifest = dict(self.valid, tags=["catalog-fixture"], requires_human_gate=False)
        self.assertEqual(self.cli(manifest, "validate").returncode, 0)
        result = self.cli(manifest, "search", "catalog-fixture")
        self.assertEqual(result.returncode, 0)
        self.assertIn(manifest["id"], result.stdout)

    def test_utf8_bom_preserves_manifest_catalog_output(self):
        for command in ("validate", "list"):
            with self.subTest(command=command):
                plain = self.cli(self.valid, command)
                self.assertEqual(plain.returncode, 0, plain.stderr)
                self.manifest.write_text(json.dumps(self.valid), encoding="utf-8-sig")
                marked = subprocess.run([sys.executable, str(self.tool), command], capture_output=True, text=True)
                self.assertEqual(marked.returncode, 0, marked.stderr)
                self.assertEqual(marked.stdout, plain.stdout)
                self.assertEqual(marked.stderr, plain.stderr)

    def test_non_utf8_manifest_names_file_without_catalog_output(self):
        self.manifest.write_bytes(
            json.dumps(dict(self.valid, title="Résumé"), ensure_ascii=False).encode("latin-1")
        )
        for command in ("validate", "list"):
            with self.subTest(command=command):
                result = subprocess.run([sys.executable, str(self.tool), command], capture_output=True, text=True)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertEqual(result.stdout, "")
                self.assertIn(f"{self.manifest}: manifest is not valid UTF-8", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_escaped_unpaired_surrogate_is_not_valid_catalog_content(self):
        for field, value in (
            ("title", "Broken\ud800"), ("summary", "Broken\udfff"),
            ("category", "\ud800"), ("tags", ["valid", "\udfff"]),
            ("capabilities", ["\ud800"]), ("\udfff", True),
        ):
            manifest = dict(self.valid)
            manifest[field] = value
            for command in (("validate",), ("list",), ("search", "Broken"),
                            ("show", self.valid["id"])):
                with self.subTest(field=repr(field), command=command):
                    result = self.cli(manifest, *command)
                    self.assertEqual(result.returncode, 1, result.stdout)
                    self.assertEqual(result.stdout, "")
                    self.assertIn(f"{self.manifest.resolve()}: manifest contains an unpaired Unicode surrogate",
                                  result.stderr)
                    self.assertNotIn("Traceback", result.stderr)

    def test_valid_supplementary_unicode_manifest(self):
        manifest = dict(self.valid, title="Palette 🎨", summary="Palette 🎨",
                        tags=["🎨"], capabilities=["🎨"])
        for command in (("validate",), ("list",), ("search", "🎨"),
                        ("show", self.valid["id"])):
            result = self.cli(manifest, *command)
            self.assertEqual(result.returncode, 0, result.stderr)
            if command[0] != "validate":
                self.assertIn("🎨", result.stdout)

    def test_duplicate_manifest_field_does_not_silently_override_metadata(self):
        raw = json.dumps(self.valid)
        self.manifest.write_text(raw[:-1] + ', "title": "Replacement title"}', encoding="utf-8")
        for command in ("validate", "list"):
            with self.subTest(command=command):
                result = subprocess.run([sys.executable, str(self.tool), command], capture_output=True, text=True)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertEqual(result.stdout, "")
                self.assertIn(f"{self.manifest}: duplicate manifest field: title", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_catalog_display_fields_keep_one_tab_separated_record(self):
        for key, command in (("title", ("list",)), ("summary", ("search", "fixture"))):
            for delimiter in "\t\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029":
                with self.subTest(field=key, delimiter=repr(delimiter)):
                    manifest = dict(self.valid, tags=["fixture"])
                    manifest[key] = f"first{delimiter}second"
                    result = self.cli(manifest, *command)
                    self.assertEqual(result.returncode, 1, "display delimiter was emitted into a catalog row")
                    self.assertEqual(result.stdout, "")
                    self.assertIn(f"{key} must not contain tabs or line breaks", result.stderr)

    def test_catalog_preserves_inline_unicode_spaces(self):
        display = "One\u00a0two\u2003three\u3000four"
        manifest = dict(self.valid, tags=["fixture"], title=display, summary=display)
        for command in (("list",), ("search", "fixture")):
            with self.subTest(command=command):
                result = self.cli(manifest, *command)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(len(result.stdout.splitlines()), 1)
                self.assertEqual(result.stdout.split("\t")[-1], display + "\n")

    def test_manifest_decoder_limits_report_the_manifest_without_traceback(self):
        # These are JSON documents that exceed runtime decoder limits,
        # not malformed JSON tokens. The CLI should still identify the file.
        prefix = json.dumps(self.valid)[:-1] + ', "extra": '
        values = ["[" * 16384 + "0" + "]" * 16384]
        # CPython 3.10 maintenance releases can also expose this limit.
        get_limit = getattr(sys, "get_int_max_str_digits", lambda: 0)
        digit_limit = get_limit()
        if digit_limit:
            values.append("9" * (digit_limit + 1))
        for value in values:
            self.manifest.write_text(prefix + value + "}", encoding="utf-8")
            for command in (("validate",), ("list",), ("search", "fixture"),
                            ("show", self.valid["id"])):
                with self.subTest(length=len(value), command=command):
                    result = subprocess.run([sys.executable, str(self.tool), *command],
                                            capture_output=True, text=True)
                    self.assertEqual(result.returncode, 1, result.stdout)
                    self.assertEqual(result.stdout, "")
                    self.assertIn(f"{self.manifest.resolve()}: invalid JSON:", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)
