"""Thread title work is needed only for displayed excerpts."""
from __future__ import annotations
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "skills/context-handoff-pack/scripts/codex_handoff_probe.py"


class HandoffTitleWorkTest(unittest.TestCase):
    def test_title_index_only_for_visible_text_sessions(self):
        spec = importlib.util.spec_from_file_location("handoff_title_work", SCRIPT)
        probe = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules), patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
            sys.modules.pop("session_log_utils", None)
            spec.loader.exec_module(probe)
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            codex = home / ".codex"
            sessions = codex / "sessions"
            sessions.mkdir(parents=True)
            project = home / "project"
            project.mkdir()
            for i in range(4):
                sid = f"seen-{i}"
                (sessions / f"rollout-{sid}.jsonl").write_text(json.dumps({
                    "type": "session_meta", "payload": {"id": sid, "cwd": str(project)},
                }) + "\n", encoding="utf-8")
            (codex / "history.jsonl").write_text("".join(
                json.dumps({"session_id": f"seen-{i}", "text": "continue pytest", "ts": i}) + "\n"
                for i in range(4)
            ), encoding="utf-8")
            index = codex / "session_index.jsonl"
            rows = [{"id": f"unmatched-{i}", "thread_name": "untouched"} for i in range(20_000)]
            rows.extend({"id": f"seen-{i}", "thread_name": f"initial-{i}"} for i in range(4))
            rows.extend([{"id": "seen-3", "thread_name": "Final title"},
                         {"id": "seen-3", "thread_name": " "},
                         {"id": "seen-3", "thread_name": 12}])
            index.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            source = probe.iter_jsonl
            loaded = probe.load_titles
            scans, retained = [], []
            def monitor(path):
                for row in source(path):
                    if path == index:
                        scans.append(1)
                    yield row
            def titles(*args, **kwargs):
                result = loaded(*args, **kwargs)
                retained.append(len(result))
                return result
            for limit, include, expected_ids, expected_titles, expected_scans, expected_retained in [
                (1, False, ["seen-3"], [None], 0, []),
                (0, True, [], [], 0, []),
                (1, True, ["seen-3"], ["Final title"], len(rows), [1]),
                (-1, True, ["seen-3", "seen-2", "seen-1"],
                 ["Final title", "initial-2", "initial-1"], len(rows), [3]),
            ]:
                with self.subTest(limit=limit, include=include):
                    scans.clear()
                    retained.clear()
                    with patch.object(probe, "iter_jsonl", monitor), patch.object(probe, "load_titles", titles):
                        result = probe.probe(home, str(project), None, limit, include)
                    self.assertEqual(result["matching_sessions"], 4)
                    self.assertEqual([s["session_id"] for s in result["sessions"]], expected_ids)
                    self.assertEqual([s["thread_title"] for s in result["sessions"]], expected_titles)
                    self.assertEqual(len(scans), expected_scans)
                    self.assertEqual(retained, expected_retained)
