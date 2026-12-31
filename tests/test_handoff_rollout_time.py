"""Rollout timestamps provide the ordering fallback for undated history."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PROBE = Path(__file__).resolve().parents[1] / "skills/context-handoff-pack/scripts/codex_handoff_probe.py"


class HandoffRolloutTimeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.codex = self.home / ".codex"

    def rollout(self, sid, stamp, folder="sessions"):
        path = self.codex / folder / f"rollout-{sid}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({
            "type": "session_meta", "timestamp": stamp,
            "payload": {"id": sid, "cwd": str(self.home)},
        }) + "\n", encoding="utf-8")

    def sessions(self, *args):
        output = subprocess.check_output([
            sys.executable, str(PROBE), "--home", str(self.home), "--cwd", str(self.home),
            "--format", "json", *args,
        ], text=True)
        return json.loads(output)["sessions"]

    def test_undated_history_uses_numeric_rollout_instants_before_limiting(self):
        stamps = {
            "iso": "2023-11-14T22:13:19Z", "seconds": 1700000000,
            "millis": 1700000000500, "dated": 1800000000, "missing": None,
        }
        for sid, stamp in stamps.items():
            self.rollout(sid, stamp)
        (self.codex / "history.jsonl").write_text("".join(json.dumps({
            "session_id": sid, "text": "continue", "ts": 1 if sid == "dated" else None,
        }) + "\n" for sid in stamps), encoding="utf-8")
        for args in (("--limit", "1"), ("--include-text",)):
            with self.subTest(args=args):
                rows = self.sessions(*args)
                expected = [
                    ("millis", "2023-11-14T22:13:20.500000+00:00"),
                    ("seconds", "2023-11-14T22:13:20+00:00"),
                    ("iso", stamps["iso"]), ("dated", "1970-01-01T00:00:01+00:00"),
                    ("missing", ""),
                ]
                self.assertEqual([(s["session_id"], s["updated_at"]) for s in rows],
                                 expected[:1] if "--limit" in args else expected)

    def test_metadata_only_epoch_survives_without_inventing_history(self):
        for folder, stamp in (("sessions", 0), ("archived_sessions", 0.0)):
            with self.subTest(folder=folder):
                self.rollout(folder, stamp, folder)
                session, = self.sessions("--session-id", folder)
                self.assertEqual(session["updated_at"], "1970-01-01T00:00:00+00:00")
                self.assertEqual(session["history_rows"], 0)
                self.assertEqual(session["recent"], [])
