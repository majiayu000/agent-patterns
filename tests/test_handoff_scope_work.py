"""Repository-scope work should depend on distinct saved paths, not rows."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "skills/context-handoff-pack/scripts/codex_handoff_probe.py"


class HandoffScopeWorkTest(unittest.TestCase):
    def test_probe_reuses_scope_decisions_including_negative_matches(self):
        spec = importlib.util.spec_from_file_location("handoff_scope_work", SCRIPT)
        probe = importlib.util.module_from_spec(spec)
        with patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
            spec.loader.exec_module(probe)

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            codex = home / ".codex"
            sessions = codex / "sessions"
            sessions.mkdir(parents=True)
            project = home / "project"
            project.mkdir()
            nested = project / "nested"
            nested.mkdir()
            other = home / "other"
            other.mkdir()
            for repo in (project, other):
                subprocess.run(["git", "init", "-q", str(repo)], check=True)

            def write(path, rows):
                path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

            locations = {"one": nested, "two": nested, "three": project, "four": other, "five": other}
            for sid, cwd in locations.items():
                write(sessions / f"rollout-{sid}.jsonl", [{"type": "session_meta", "payload": {"id": sid, "cwd": str(cwd)}}])
            write(codex / "history.jsonl", [
                {"session_id": sid, "ts": i, "text": f"pytest event {i}"}
                for i in range(200) for sid in locations
            ])
            for include_text in (False, True):
                with self.subTest(include_text=include_text):
                    with patch.object(probe, "same_repository_scope", wraps=probe.same_repository_scope) as match:
                        result = probe.probe(home, str(project), None, 8, include_text)
                    self.assertEqual([s["session_id"] for s in result["sessions"]], ["one", "two", "three"])
                    self.assertTrue(all(s["history_rows"] == 200 for s in result["sessions"]))
                    self.assertTrue(all(s["signals"] == {"verification": 200} for s in result["sessions"]))
                    self.assertEqual(match.call_count, 3, f"repository scope checks: {match.call_count}")
            # Cache belongs to one probe, not the process, and explicit IDs skip scope.
            with patch.object(probe, "same_repository_scope", wraps=probe.same_repository_scope) as match:
                result = probe.probe(home, str(other), None, 8, False)
                self.assertEqual([s["session_id"] for s in result["sessions"]], ["four", "five"])
                self.assertEqual(match.call_count, 3)
            with patch.object(probe, "same_repository_scope", wraps=probe.same_repository_scope) as match:
                result = probe.probe(home, str(project), "four", 8, False)
                self.assertEqual([s["session_id"] for s in result["sessions"]], ["four"])
                self.assertEqual(match.call_count, 0)
