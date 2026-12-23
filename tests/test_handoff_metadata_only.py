from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "skills/context-handoff-pack/scripts/codex_handoff_probe.py"


class HandoffMetadataOnlyTest(unittest.TestCase):
    def test_explicit_session_uses_rollout_metadata_without_history(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            session_dir = home / ".codex/sessions"
            session_dir.mkdir(parents=True)
            project = home / "original-project"
            project.mkdir()
            other = home / "current-project"
            other.mkdir()
            rollout = session_dir / "rollout-wanted.jsonl"
            timestamp = "2026-05-01T12:34:56Z"
            rollout.write_text(json.dumps({
                "type": "session_meta",
                "timestamp": timestamp,
                "payload": {"id": "wanted", "cwd": str(project)},
            }) + "\n", encoding="utf-8")
            (home / ".codex/session_index.jsonl").write_text(
                json.dumps({"id": "wanted", "thread_name": "Synthetic handoff"}) + "\n",
                encoding="utf-8",
            )
            (home / ".codex/history.jsonl").write_text(
                json.dumps({"session_id": "unrelated", "text": "continue pytest", "ts": 123}) + "\n",
                encoding="utf-8",
            )

            def run(session_id: str, include_text: bool = False) -> dict:
                command = [
                    sys.executable, str(PROBE), "--home", str(home),
                    "--cwd", str(other), "--session-id", session_id, "--format", "json",
                ]
                if include_text:
                    command.append("--include-text")
                output = subprocess.run(command, capture_output=True, text=True, check=True)
                return json.loads(output.stdout)

            for include_text in (False, True):
                with self.subTest(include_text=include_text):
                    result = run("wanted", include_text)
                    self.assertEqual(result["matching_sessions"], 1)
                    self.assertEqual(len(result["sessions"]), 1)
                    session = result["sessions"][0]
                    self.assertEqual(session["session_id"], "wanted")
                    self.assertEqual(session["rollout"], str(rollout))
                    self.assertEqual(session["cwd"], str(project))
                    self.assertEqual(session["updated_at"], timestamp)
                    self.assertEqual(session["history_rows"], 0)
                    self.assertEqual(session["signals"], {})
                    self.assertEqual(session["recent"], [])
                    self.assertEqual(session["thread_title"], "Synthetic handoff" if include_text else None)
            self.assertEqual(run("missing")["matching_sessions"], 0)
