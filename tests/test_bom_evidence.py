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


class BomEvidenceTest(unittest.TestCase):
    def test_imported_evidence_with_utf8_signature_matches_plain_utf8(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            project = home / "project"
            project.mkdir()
            files = {
                ".codex/sessions/rollout-one.jsonl": [
                    {"type": "session_meta", "payload": {"id": "one", "cwd": str(project)}},
                ],
                ".codex/history.jsonl": [
                    {"session_id": "one", "text": "review this PR", "ts": 1},
                    {"session_id": "one", "text": "second review this PR", "ts": 2},
                ],
                ".codex/session_index.jsonl": [{"id": "one", "thread_name": "review this PR"}],
                ".claude/projects/project/conversation.jsonl": [
                    {"role": "user", "content": "review this PR"},
                    {"role": "user", "content": "review another PR"},
                ],
                ".claude/tasks/list/1.json": [{"subject": "review this PR"}],
            }

            def write(encoding):
                for name, rows in files.items():
                    path = home / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding=encoding)

            def run(script, *args):
                result = json.loads(subprocess.check_output([
                    sys.executable, str(script), "--home", str(home), "--format", "json", *args,
                ], text=True))
                result.pop("generated_at")
                return result

            commands = [
                (MINER, "--source", "both", "--include-examples"),
                (PROBE, "--cwd", str(project), "--include-text"),
                (PROBE, "--session-id", "one", "--include-text"),
            ]
            write("utf-8")
            plain = [run(*cmd) for cmd in commands]
            self.assertEqual(plain[0]["totals"]["texts"], 6)
            self.assertEqual(plain[1]["matching_sessions"], 1)
            self.assertEqual(plain[2]["sessions"][0]["history_rows"], 2)
            write("utf-8-sig")
            for cmd, expected in zip(commands, plain):
                with self.subTest(cmd=cmd):
                    self.assertEqual(run(*cmd), expected)
