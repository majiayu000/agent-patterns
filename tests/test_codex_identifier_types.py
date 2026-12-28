"""Imported Codex records must not coerce malformed identities into named sessions."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "skills/context-handoff-pack/scripts/codex_handoff_probe.py"
MINER = ROOT / "skills/agent-session-pattern-miner/scripts/mine_agent_sessions.py"


class CodexIdentifierTypes(unittest.TestCase):
    def test_typed_identifier_collisions_do_not_claim_named_sessions(self):
        for bad in (True, 17, 1.5, ["synthetic"], {"synthetic": 1}):
            with self.subTest(bad=bad), tempfile.TemporaryDirectory() as tmp:
                home = Path(tmp).resolve()
                codex = home / ".codex"
                sessions = codex / "sessions"
                sessions.mkdir(parents=True)
                own, unrelated = home / "own", home / "unrelated"
                own.mkdir()
                unrelated.mkdir()
                named = str(bad)

                def rows(path, *records):
                    path.write_text("".join(json.dumps(row) + "\n" for row in records), encoding="utf-8")

                def header(identity, cwd):
                    return {"type": "session_meta", "payload": {"id": identity, "cwd": str(cwd)}}

                rollout = sessions / "rollout-first.jsonl"
                rows(rollout, header(bad, unrelated), header(named, own))
                # A later file with malformed metadata must not overwrite the valid header.
                rows(sessions / "rollout-last.jsonl", header(bad, unrelated))
                rows(codex / "history.jsonl",
                     {"session_id": named, "text": "continue pytest", "ts": 100},
                     {"session_id": bad, "text": "publish release", "ts": 200})
                rows(codex / "session_index.jsonl",
                     {"id": named, "thread_name": "continue docs"},
                     {"id": bad, "thread_name": "publish docs"})

                def run(script, *args):
                    proc = subprocess.run([sys.executable, str(script), "--home", str(home),
                                           "--format", "json", *args], capture_output=True,
                                          text=True, check=True)
                    return json.loads(proc.stdout)

                result = run(PROBE, "--session-id", named, "--include-text")
                session, = result["sessions"]
                self.assertEqual(session["cwd"], str(own))
                self.assertEqual(session["rollout"], str(rollout))
                self.assertEqual(session["history_rows"], 1)
                self.assertEqual(session["thread_title"], "continue docs")
                self.assertNotIn("publish", session["signals"])
                self.assertEqual(run(PROBE, "--cwd", str(own))["matching_sessions"], 1)
                self.assertEqual(run(PROBE, "--cwd", str(unrelated))["matching_sessions"], 0)
                mined = run(MINER, "--source", "codex")
                self.assertEqual(mined["totals"]["texts"], 4)
                self.assertEqual(mined["sources"]["codex"]["session_meta"], 1)
                self.assertEqual(mined["top_projects"], [
                    {"project": str(own), "messages": 2},
                    {"project": "unknown", "messages": 2},
                ])

    def test_blank_id_is_missing_but_opaque_string_spelling_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            codex = home / ".codex"
            sessions = codex / "sessions"
            sessions.mkdir(parents=True)
            def line(value):
                return json.dumps(value) + "\n"
            def meta(sid):
                return {"type": "session_meta", "payload": {"id": sid, "cwd": str(home)}}
            (sessions / "rollout-sample.jsonl").write_text(
                line(meta("  \t")) + line(meta(" 17 ")), encoding="utf-8")
            (codex / "history.jsonl").write_text(
                line({"session_id": " 17 ", "text": "pytest", "ts": 1})
                + line({"session_id": "  \t", "text": "publish", "ts": 2}), encoding="utf-8")
            proc = subprocess.run([sys.executable, str(PROBE), "--home", str(home),
                                   "--cwd", str(home), "--format", "json"],
                                  check=True, capture_output=True, text=True)
            result = json.loads(proc.stdout)
            session, = result["sessions"]
            self.assertEqual(session["session_id"], " 17 ")
            self.assertEqual(session["history_rows"], 1)
