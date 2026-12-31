"""Handoff selection must preserve ordering without parsing stored event instants twice."""
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "skills/context-handoff-pack/scripts/codex_handoff_probe.py"


class HandoffOrderKeyReuseTest(unittest.TestCase):
    def load(self):
        spec = importlib.util.spec_from_file_location("handoff_order_key_reuse", SCRIPT)
        probe = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules), patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
            sys.modules.pop("session_log_utils", None)
            spec.loader.exec_module(probe)
        return probe

    def test_ordering_reuses_parsed_event_keys_and_retains_metadata_fallback(self):
        probe = self.load()
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            codex = home / ".codex"
            sessions = codex / "sessions"
            sessions.mkdir(parents=True)
            stamps = ["2026-06-01T03:00:00+03:00", "2026-06-01T00:00:00Z", 0, "invalid", None]
            n = 1024
            with (codex / "history.jsonl").open("w", encoding="utf-8") as stream:
                for i in range(n):
                    stamp = stamps[i % len(stamps)]
                    sid = str(i)
                    (sessions / f"rollout-{sid}.jsonl").write_text(json.dumps({
                        "type": "session_meta", "timestamp": "2026-05-01T00:00:00Z",
                        "payload": {"id": sid, "cwd": str(home)}
                    }) + "\n", encoding="utf-8")
                    stream.write(json.dumps({"session_id": sid, "ts": stamp, "text": "pytest fixture"}) + "\n")
            for limit in (8, -1):
                for include_text in (True, False):
                    with self.subTest(limit=limit, include_text=include_text):
                        with patch.object(probe, "chronological_key", wraps=probe.chronological_key) as key:
                            result = probe.probe(home, str(home), None, limit, include_text)
                        self.assertEqual(result["matching_sessions"], n)
                        items = result["sessions"]
                        expected = sorted(range(n), key=lambda i: {0:3,1:3,2:1,3:0,4:2}[i%5], reverse=True)[:limit]
                        self.assertEqual([item["session_id"] for item in items], list(map(str, expected)))
                        missing = len(range(4, n, 5))
                        expected_calls = n + missing if include_text else n
                        print(f"limit={limit}, text={include_text}, time key calls={key.call_count}, expected={expected_calls}")
                        self.assertEqual(key.call_count, expected_calls)

            # A named session may have metadata only. Its timestamp is still parsed.
            (codex / "history.jsonl").write_text("", encoding="utf-8")
            with patch.object(probe, "chronological_key", wraps=probe.chronological_key) as key:
                single = probe.probe(home, str(home), "4", 1, False)
            self.assertEqual(single["sessions"][0]["updated_at"], "2026-05-01T00:00:00Z")
            self.assertEqual(key.call_count, 1)
