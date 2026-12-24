from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MINER = ROOT / "skills/agent-session-pattern-miner/scripts/mine_agent_sessions.py"


class SourceAvailabilityTest(unittest.TestCase):
    def test_partial_scan_distinguishes_missing_sources_from_empty_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            codex = home / ".codex"
            claude = home / ".claude"
            codex.mkdir()
            claude.mkdir()
            (codex / "session_index.jsonl").write_text(
                json.dumps({"id": "one", "thread_name": "review this PR"}) + "\n",
                encoding="utf-8",
            )
            # Present but empty project source; tasks and Codex history absent.
            (claude / "projects").mkdir()

            def run(fmt):
                return subprocess.check_output([
                    sys.executable, str(MINER), "--home", str(home),
                    "--source", "both", "--format", fmt,
                ], text=True)

            partial = json.loads(run("json"))
            self.assertEqual(partial["totals"]["texts"], 1)
            self.assertIn("Codex history: unavailable", run("text"))
            self.assertIn("Claude tasks: unavailable", run("text"))
            self.assertFalse(partial["sources"]["codex"]["history_available"])
            self.assertTrue(partial["sources"]["codex"]["session_index_available"])
            self.assertFalse(partial["sources"]["codex"]["rollouts_available"])
            self.assertTrue(partial["sources"]["claude"]["projects_available"])
            self.assertFalse(partial["sources"]["claude"]["tasks_available"])

            (codex / "history.jsonl").touch()
            (codex / "sessions").mkdir()
            (claude / "tasks").mkdir()
            complete = json.loads(run("json"))
            self.assertEqual(complete["totals"], partial["totals"])
            self.assertTrue(complete["sources"]["codex"]["history_available"])
            self.assertTrue(complete["sources"]["codex"]["rollouts_available"])
            self.assertTrue(complete["sources"]["claude"]["tasks_available"])
            self.assertNotIn("unavailable", run("text"))
