from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MINER = ROOT / "skills/agent-session-pattern-miner/scripts/mine_agent_sessions.py"
PROBE = ROOT / "skills/context-handoff-pack/scripts/codex_handoff_probe.py"


class CodexEvidenceTypesTest(unittest.TestCase):
    def test_nontext_records_are_not_user_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            codex = home / ".codex"
            (codex / "sessions").mkdir(parents=True)
            def write(path, rows):
                path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            write(codex / "sessions/rollout-one.jsonl", [{
                "type": "session_meta", "payload": {"id": "one", "cwd": str(home)},
            }])
            write(codex / "history.jsonl", [
                {"session_id": "one", "text": value, "ts": i}
                for i, value in enumerate([
                    "review this PR", {"error": "publish release"}, ["deploy production"],
                    17, True, None, "   "
                ], 1)
            ])
            write(codex / "session_index.jsonl", [
                {"id": "one", "thread_name": "review this PR"},
                {"id": "one", "thread_name": {"metadata": "publish release"}},
                {"id": "one", "thread_name": ["deploy production"]},
                {"id": "one", "thread_name": 7},
            ])

            def run(script, *args):
                return json.loads(subprocess.check_output([
                    sys.executable, str(script), "--home", str(home), "--format", "json", *args,
                ], text=True))

            with self.subTest("miner"):
                result = run(MINER, "--source", "codex", "--include-examples")
                self.assertEqual(result["totals"]["codex_history_rows"], 1)
                self.assertEqual(result["totals"]["codex_thread_titles"], 1)
                self.assertEqual(result["totals"]["texts"], 2)
                self.assertEqual({c["id"] for c in result["categories"]}, {"pr_gate_merge"})
            with self.subTest("handoff"):
                result = run(PROBE, "--session-id", "one", "--include-text")
                session = result["sessions"][0]
                self.assertEqual(session["history_rows"], 1)
                self.assertEqual(session["thread_title"], "review this PR")
                self.assertEqual([row["text"] for row in session["recent"]], ["review this PR"])
