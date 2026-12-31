"""Partial scans must not look like complete scans with less evidence."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

MINER = Path(__file__).resolve().parents[1] / "skills/agent-session-pattern-miner/scripts/mine_agent_sessions.py"


class MinerPartialScanTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)

    def write(self, path, text):
        dest = self.home / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")

    def scan(self, fmt, source="both"):
        result = subprocess.run(
            [sys.executable, str(MINER), "--home", str(self.home), "--source", source, "--format", fmt],
            text=True, capture_output=True, check=True,
        )
        self.assertNotIn("discarded-example", result.stdout + result.stderr)
        return result.stdout

    def test_partial_scans_report_files_not_rows_and_keep_valid_evidence(self):
        bad = "discarded-example\n"
        self.write(".codex/history.jsonl", bad * 3 + '{"session_id":"a","text":"review PR"}\n')
        self.write(".codex/session_index.jsonl", bad)
        self.write(".codex/sessions/rollout-a.jsonl",
                   bad + '{"type":"session_meta","payload":{"id":"a","cwd":"example"}}\n')
        self.write(".claude/projects/one/discarded-example.jsonl",
                   bad * 2 + '{"type":"user","content":"review PR"}\n')
        self.write(".claude/tasks/discarded-example.json", bad)
        result = json.loads(self.scan("json"))
        self.assertEqual(result["totals"]["texts"], 2)
        self.assertEqual(result["totals"]["claude_task_parse_errors"], 1)
        self.assertEqual(result["sources"]["codex"]["session_meta"], 1)
        text = self.scan("text")
        for name, count in (("codex", 3), ("claude", 2)):
            with self.subTest(source=name):
                expected = {"files": count, "JSONDecodeError": count}
                self.assertEqual(result["sources"][name]["file_errors"], expected)
                self.assertIn(f"{name}: partial scan ({count} files; JSONDecodeError={count})", text)
                self.assertEqual(json.loads(self.scan("json", name))["sources"], {name: result["sources"][name]})

    def test_blank_lines_and_non_record_json_are_not_parse_errors(self):
        self.write(".codex/history.jsonl", "\n \n[]\n")
        self.write(".codex/sessions/rollout-b.jsonl", "\n {}\n")
        self.write(".claude/projects/one/clean.jsonl", "null\n")
        for source in json.loads(self.scan("json"))["sources"].values():
            self.assertNotIn("file_errors", source)
        self.assertNotIn("partial scan", self.scan("text"))
