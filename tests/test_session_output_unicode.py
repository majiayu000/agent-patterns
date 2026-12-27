"""Imported JSONL may contain escaped lone surrogates despite UTF-8 decoding."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MINER = ROOT / "skills/agent-session-pattern-miner/scripts/mine_agent_sessions.py"
PROBE = ROOT / "skills/context-handoff-pack/scripts/codex_handoff_probe.py"


class SessionOutputUnicodeTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()
        self.codex = self.home / ".codex"
        (self.codex / "sessions").mkdir(parents=True)

    def write_jsonl(self, path, rows):
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    def run_cli(self, script, *args):
        # Require genuinely valid UTF-8, even on a console configured to
        # report encoding errors rather than escape or ignore characters.
        result = subprocess.run(
            [sys.executable, str(script), "--home", str(self.home), *args],
            env={**os.environ, "PYTHONIOENCODING": "utf-8:strict"},
            capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        return result.stdout.decode("utf-8")

    def fixture(self, malformed, *, valid_cwd=False):
        cwd = str(self.home / "project") if valid_cwd else f"/synthetic/project-{malformed}-😀"
        sid = f"wanted-{malformed}"
        text = f"review PR {malformed} naïve 😀 api_key=synthetic-only"
        title = f"continue handoff {malformed} 😀"
        self.write_jsonl(self.codex / "sessions/rollout-test.jsonl", [{
            "type": "session_meta", "timestamp": "2026-05-01T12:00:00Z",
            "payload": {"id": sid, "cwd": cwd},
        }])
        self.write_jsonl(self.codex / "history.jsonl", [{
            "session_id": sid, "timestamp": "2026-05-01T12:01:00Z", "text": text,
        }])
        self.write_jsonl(self.codex / "session_index.jsonl", [{
            "id": sid, "thread_name": title,
        }])
        if valid_cwd:
            Path(cwd).mkdir(exist_ok=True)
        return cwd

    def normalize(self, output, format):
        if format == "json":
            data = json.loads(output)
            data.pop("generated_at")
            return data
        return output

    def test_miner_projects_and_examples_are_valid_utf8(self):
        for malformed in ("\ud800", "\udc80", "\udfff"):
            for format in ("text", "json"):
                with self.subTest(malformed=repr(malformed), format=format):
                    self.fixture(malformed)
                    args = ("--source", "codex", "--format", format, "--include-examples")
                    actual = self.run_cli(MINER, *args)
                    self.fixture("\ufffd")
                    expected = self.run_cli(MINER, *args)
                    self.assertEqual(self.normalize(actual, format), self.normalize(expected, format))
                    self.assertIn("\ufffd", actual)
                    self.assertIn("😀", actual)
                    self.assertNotIn("synthetic-only", actual)

    def test_handoff_titles_metadata_and_examples_are_valid_utf8(self):
        for malformed in ("\ud800", "\udc80", "\udfff"):
            for format in ("text", "json"):
                with self.subTest(malformed=repr(malformed), format=format):
                    cwd = self.fixture(malformed, valid_cwd=True)
                    args = ("--cwd", cwd, "--format", format, "--include-text")
                    actual = self.run_cli(PROBE, *args)
                    self.fixture("\ufffd", valid_cwd=True)
                    expected = self.run_cli(PROBE, *args)
                    self.assertEqual(self.normalize(actual, format), self.normalize(expected, format))
                    self.assertIn("\ufffd", actual)
                    self.assertIn("😀", actual)
                    self.assertNotIn("synthetic-only", actual)
                    self.assertIn("[REDACTED]", actual)

    def test_all_vendored_output_helpers_preserve_redaction_and_unicode(self):
        for path in ROOT.glob("skills/*/scripts/session_log_utils.py"):
            with self.subTest(path=path):
                spec = importlib.util.spec_from_file_location("unicode_output_test", path)
                utils = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(utils)
                data = {"text-\ud800": ["雪\udc01😀", "api_key=synthetic-only"],
                        "apiKey": "synthetic-only\ud800"}
                output = utils.sanitize_output(data)
                self.assertEqual(output, {"text-\ufffd": ["雪\ufffd😀", "api_key=[REDACTED]"],
                                          "apiKey": "[REDACTED]"})
                self.assertEqual(json.loads(json.dumps(output, ensure_ascii=False).encode("utf-8")), output)
