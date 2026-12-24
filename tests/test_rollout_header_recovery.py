"""Incomplete metadata rows must not hide valid later headers."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "skills/context-handoff-pack/scripts/codex_handoff_probe.py"
MINER = ROOT / "skills/agent-session-pattern-miner/scripts/mine_agent_sessions.py"


class RolloutHeaderRecovery(unittest.TestCase):
    def test_recover_first_usable_metadata_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            sessions = home / ".codex/sessions"
            sessions.mkdir(parents=True)
            project = home / "project"
            project.mkdir()
            stamp = "2026-05-01T12:00:00Z"
            rollout = sessions / "rollout-wanted.jsonl"
            rows = [
                {"type": "session_meta", "payload": {}},
                {"type": "session_meta", "payload": {"id": None}},
                {"type": "session_meta", "payload": {"id": "", "cwd": str(home)}},
                {"type": "session_meta", "timestamp": stamp, "payload": {"id": "wanted", "cwd": str(project)}},
                {"type": "session_meta", "payload": {"id": "later", "cwd": str(home)}},
            ]
            rollout.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            (home / ".codex/history.jsonl").write_text(
                json.dumps({"session_id": "wanted", "text": "review this PR", "ts": 123}) + "\n", encoding="utf-8"
            )

            def run(script, *args):
                result = subprocess.run(
                    [sys.executable, str(script), "--home", str(home), "--format", "json", *args],
                    check=True, capture_output=True, text=True,
                )
                return json.loads(result.stdout)

            with self.subTest("repository handoff"):
                result = run(PROBE, "--cwd", str(project))
                self.assertEqual(result["matching_sessions"], 1)
                self.assertEqual(result["sources"]["session_meta"], 1)
                self.assertEqual(result["sessions"][0]["rollout"], str(rollout))
                self.assertEqual(result["sessions"][0]["cwd"], str(project))
            with self.subTest("miner grouping"):
                result = run(MINER, "--source", "codex")
                self.assertEqual(result["sources"]["codex"]["session_meta"], 1)
                self.assertEqual(result["top_projects"], [{"project": str(project), "messages": 1}])
            with self.subTest("later valid header does not override first"):
                result = run(PROBE, "--session-id", "later")
                self.assertEqual(result["matching_sessions"], 0)
