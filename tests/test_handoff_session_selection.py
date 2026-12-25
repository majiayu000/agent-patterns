"""Only visible handoff sessions need complete report summaries."""
import collections
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "skills/context-handoff-pack/scripts/codex_handoff_probe.py"


class HandoffSessionSelection(unittest.TestCase):
    def test_select_before_materializing_summaries(self):
        spec = importlib.util.spec_from_file_location("handoff_selection", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules), patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
            sys.modules.pop("session_log_utils", None)
            spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            codex = home / ".codex"
            (codex / "sessions").mkdir(parents=True)
            n = 128
            for i in range(n):
                (codex / "sessions" / f"rollout-{i}.jsonl").write_text(
                    json.dumps({"type": "session_meta", "payload": {"id": str(i), "cwd": str(home)}}) + "\n",
                    encoding="utf-8",
                )
            with (codex / "history.jsonl").open("w", encoding="utf-8") as stream:
                for i in range(n):
                    stream.write(json.dumps({"session_id": str(i), "ts": i % 5,
                                             "text": "pytest failed synthetic example"}) + "\n")
            full = module.probe(home, str(home), None, n, True)
            self.assertEqual(full["matching_sessions"], n)
            self.assertEqual([s["session_id"] for s in full["sessions"][:8]],
                             [str(i) for i in range(4, 44, 5)])
            original = collections.Counter.most_common
            for limit in (0, 1, 8, n, n + 3, -1, -n, -n-1):
                calls = []
                def counted(counter, *args, **kwargs):
                    calls.append(1)
                    return original(counter, *args, **kwargs)
                with patch.object(collections.Counter, "most_common", counted):
                    limited = module.probe(home, str(home), None, limit, True)
                self.assertEqual(limited["matching_sessions"], n)
                self.assertEqual(limited["sessions"], full["sessions"][:limit])
                self.assertEqual(len(calls), len(limited["sessions"]))
