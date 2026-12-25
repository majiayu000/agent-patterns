from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "skills/context-handoff-pack/scripts/codex_handoff_probe.py"


class HandoffTimestampWorkTest(unittest.TestCase):
    def test_probe_converts_each_history_timestamp_once_and_keeps_stable_ties(self):
        spec = importlib.util.spec_from_file_location("handoff_timestamp_work", SCRIPT)
        probe = importlib.util.module_from_spec(spec)
        with patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
            spec.loader.exec_module(probe)

        stamps = [None, "", "invalid", 0, "2026-05-01T00:00:00Z",
                  "2026-05-01T01:00:00+01:00", "2026-05-01T00:00:00.000Z"]
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            codex = home / ".codex"
            codex.mkdir()
            rows = [{"session_id": "synthetic", "ts": stamp, "text": f"pytest event {i}"}
                    for i, stamp in enumerate(stamps * 100)]
            (codex / "history.jsonl").write_text(
                "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            for include_text in (True, False):
                with self.subTest(include_text=include_text):
                    with patch.object(probe, "utc_iso_from_timestamp",
                                      wraps=probe.utc_iso_from_timestamp) as convert:
                        result = probe.probe(home, str(home), "synthetic", 8, include_text)
                    session, = result["sessions"]
                    self.assertEqual(session["history_rows"], 700)
                    self.assertEqual(session["updated_at"], stamps[-1])
                    self.assertEqual([row["text"] for row in session["recent"]],
                                     ["pytest event 697", "pytest event 698", "pytest event 699"]
                                     if include_text else [])
                    self.assertLessEqual(convert.call_count, len(rows),
                                         f"timestamp conversions: {convert.call_count}")
