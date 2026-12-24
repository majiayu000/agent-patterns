"""Synthetic history timestamps outside float/datetime range remain evidence."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "skills/context-handoff-pack/scripts/codex_handoff_probe.py"


class TimestampRangeTest(unittest.TestCase):
    def test_out_of_range_timestamp_uses_existing_text_fallback(self):
        for skill in ("agent-patterns", "context-handoff-pack"):
            spec = importlib.util.spec_from_file_location(
                skill, ROOT / "skills" / skill / "scripts/session_log_utils.py"
            )
            utils = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(utils)
            with self.subTest(skill=skill):
                for value in (10**400, -(10**400), 10**25):
                    self.assertEqual(utils.utc_iso_from_timestamp(value), str(value))
                self.assertEqual(utils.utc_iso_from_timestamp(0), "1970-01-01T00:00:00+00:00")
                self.assertEqual(utils.utc_iso_from_timestamp(1700000000000),
                                 "2023-11-14T22:13:20+00:00")

    def test_malformed_large_timestamp_does_not_hide_healthy_sessions(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            project = home / "project"
            project.mkdir()
            sessions = home / ".codex/sessions"
            sessions.mkdir(parents=True)
            for sid in ("mixed", "invalid", "ordinary"):
                (sessions / f"rollout-{sid}.jsonl").write_text(json.dumps({
                    "type": "session_meta", "payload": {"id": sid, "cwd": str(project)},
                }) + "\n", encoding="utf-8")
            data = [("mixed", 10**400), ("mixed", 2), ("invalid", 10**401), ("ordinary", 1)]
            (home / ".codex/history.jsonl").write_text("".join(json.dumps({
                "session_id": sid, "ts": stamp, "text": "synthetic test result",
            }) + "\n" for sid, stamp in data), encoding="utf-8")
            for include_text in (False, True):
                cmd = [sys.executable, str(PROBE), "--home", str(home), "--cwd",
                       str(project), "--format", "json"]
                if include_text:
                    cmd.append("--include-text")
                result = subprocess.run(cmd, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                rows = json.loads(result.stdout)["sessions"]
                self.assertEqual([row["session_id"] for row in rows], ["mixed", "ordinary", "invalid"])
                self.assertEqual(rows[0]["updated_at"], "1970-01-01T00:00:02+00:00")
                self.assertEqual(rows[0]["history_rows"], 2)
                self.assertEqual(rows[-1]["updated_at"], str(10**401))
                self.assertEqual([row["ts"] for row in rows[0]["recent"]], [10**400, 2] if include_text else [])
