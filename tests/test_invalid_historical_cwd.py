"""Malformed saved path metadata must not abort a healthy scoped probe."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class InvalidHistoricalCwdTest(unittest.TestCase):
    def run_cmd(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(list(args), cwd=ROOT, text=True, capture_output=True, check=False)

    @staticmethod
    def write_jsonl(path, rows):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    @staticmethod
    def load_module(name, path):
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_handoff_probe_tolerates_invalid_historical_cwd_characters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            project = home / "project"
            result = self.run_cmd("git", "init", str(project))
            self.assertEqual(result.returncode, 0, result.stderr)
            locations = {"known": str(project), "nul": str(project) + "\0bad",
                         "surrogate": str(project) + "/\ud800bad"}
            self.write_jsonl(
                home / ".codex/history.jsonl",
                [{"session_id": sid, "text": f"{sid} synthetic marker", "ts": i}
                 for i, sid in enumerate(locations)],
            )
            for sid, cwd in locations.items():
                self.write_jsonl(
                    home / f".codex/sessions/rollout-{sid}.jsonl",
                    [{"type": "session_meta", "payload": {"id": sid, "cwd": cwd}}],
                )
            for skill in ("agent-patterns", "context-handoff-pack", "agent-session-pattern-miner"):
                utils = self.load_module(
                    f"{skill.replace('-', '_')}_invalid_cwd_utils",
                    ROOT / "skills" / skill / "scripts/session_log_utils.py",
                )
                for cwd in (locations["nul"], locations["surrogate"]):
                    with self.subTest(skill=skill, cwd=repr(cwd)):
                        self.assertFalse(utils.same_repository_scope(cwd, str(project)))
                        self.assertFalse(utils.same_repository_scope(str(project), cwd))
                        self.assertTrue(utils.same_repository_scope(cwd, cwd))
            result = self.run_cmd(
                sys.executable, "skills/context-handoff-pack/scripts/codex_handoff_probe.py",
                "--home", str(home), "--cwd", str(project), "--include-text", "--format", "json",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual([row["session_id"] for row in json.loads(result.stdout)["sessions"]], ["known"])
            self.assertNotIn("nul synthetic marker", result.stdout)
            self.assertNotIn("surrogate synthetic marker", result.stdout)
