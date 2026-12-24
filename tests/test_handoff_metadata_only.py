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

    def test_recent_session_limit_uses_chronology_not_timestamp_spelling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            session_dir = home / ".codex/sessions"
            session_dir.mkdir(parents=True)
            project = home / "project"
            project.mkdir()
            entries = [
                ("whole", "2026-05-01T12:00:00Z"),
                ("fraction", "2026-05-01T12:00:00.5Z"),
                ("offset-older", "2026-05-01T15:00:00+04:00"),
                ("offset-newer", "2026-05-01T08:30:00-04:00"),
                ("invalid", "unknown"),
                ("missing", ""),
            ]
            history = []
            for sid, stamp in entries:
                (session_dir / f"rollout-{sid}.jsonl").write_text(json.dumps({
                    "type": "session_meta", "payload": {"id": sid, "cwd": str(project)}
                }) + "\n", encoding="utf-8")
                history.append({"session_id": sid, "text": "continue pytest", "timestamp": stamp})
            (home / ".codex/history.jsonl").write_text(
                "".join(json.dumps(row) + "\n" for row in history), encoding="utf-8"
            )

            def run(limit):
                output = subprocess.run([
                    sys.executable, str(PROBE), "--home", str(home), "--cwd", str(project),
                    "--limit", str(limit), "--format", "json",
                ], capture_output=True, text=True, check=True)
                return json.loads(output.stdout)

            result = run(3)
            self.assertEqual(result["matching_sessions"], 6)
            self.assertEqual([s["session_id"] for s in result["sessions"]],
                             ["offset-newer", "fraction", "whole"])
            self.assertEqual(result["sessions"][0]["updated_at"], entries[3][1])
            all_sessions = run(8)["sessions"]
            self.assertEqual([s["session_id"] for s in all_sessions],
                             ["offset-newer", "fraction", "whole", "offset-older", "invalid", "missing"])

    def test_reordered_history_uses_actual_latest_event_and_recent_text(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            sessions = home / '.codex/sessions'
            sessions.mkdir(parents=True)
            project = home / 'project'
            project.mkdir()
            for sid in ('newest', 'other'):
                (sessions / f'rollout-{sid}.jsonl').write_text(json.dumps({
                    'type': 'session_meta', 'payload': {'id': sid, 'cwd': str(project)}
                }) + '\n')
            records = [
                ('newest', '2026-05-01T12:30:00Z', 'latest'),
                ('newest', '2026-05-01T12:15:00Z', 'middle'),
                ('newest', '2026-05-01T13:00:00+02:00', 'oldest'),
                ('newest', 'not-a-timestamp', 'unknown'),
                ('other', '2026-05-01T12:20:00Z', 'other project request'),
            ]
            (home / '.codex/history.jsonl').write_text(''.join(json.dumps({
                'session_id': sid, 'text': text, 'timestamp': stamp,
            }) + '\n' for sid, stamp, text in records))
            def run(include_text: bool) -> dict:
                cmd = [sys.executable, str(PROBE), '--home', str(home), '--cwd', str(project),
                       '--limit', '1', '--format', 'json']
                if include_text:
                    cmd.append('--include-text')
                return json.loads(subprocess.run(cmd, check=True, capture_output=True, text=True).stdout)
            for include_text in (False, True):
                with self.subTest(include_text=include_text):
                    result = run(include_text)
                    self.assertEqual(result['matching_sessions'], 2)
                    session = result['sessions'][0]
                    self.assertEqual(session['session_id'], 'newest')
                    self.assertEqual(session['updated_at'], '2026-05-01T12:30:00Z')
                    self.assertEqual(session['history_rows'], 4)
                    self.assertEqual([entry['text'] for entry in session['recent']],
                                     ['oldest', 'middle', 'latest'] if include_text else [])

    def test_named_archived_rollout_recovers_location_without_widening_scope(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            codex = home / ".codex"
            archive = codex / "archived_sessions"
            archive.mkdir(parents=True)
            project = home / "archived-project"
            project.mkdir()
            other = home / "current-project"
            other.mkdir()
            path = archive / "rollout-2026-05-01T12-00-00-wanted.jsonl"
            record = {
                "type": "session_meta", "timestamp": "2026-05-01T12:00:00Z",
                "payload": {"id": "wanted", "cwd": str(project)},
            }
            path.write_text(json.dumps(record) + "\n")
            (archive / "rollout-2026-05-02T12-00-00-unrelated.jsonl").write_text(
                json.dumps({"type": "session_meta", "payload": {"id": "unrelated", "cwd": str(other)}}) + "\n"
            )

            def run(*args):
                output = subprocess.run([
                    sys.executable, str(PROBE), "--home", str(home),
                    "--cwd", str(other), "--format", "json", *args,
                ], check=True, capture_output=True, text=True)
                return json.loads(output.stdout)

            result = run("--session-id", "wanted")
            self.assertEqual(result["matching_sessions"], 1)
            session = result["sessions"][0]
            self.assertEqual(session["rollout"], str(path))
            self.assertEqual(session["cwd"], str(project))
            self.assertEqual(session["updated_at"], record["timestamp"])
            self.assertEqual(session["history_rows"], 0)
            self.assertEqual(session["signals"], {})
            self.assertEqual(result["sources"]["rollout_files"], 1)

            (codex / "history.jsonl").write_text(json.dumps({
                "session_id": "wanted", "text": "continue pytest", "ts": 1777636800,
            }) + "\n")
            session = run("--session-id", "wanted")["sessions"][0]
            self.assertEqual(session["rollout"], str(path))
            self.assertEqual(session["history_rows"], 1)
            self.assertEqual(run()["matching_sessions"], 0)

            live = codex / "sessions"
            live.mkdir()
            live_path = live / path.name
            live_path.write_text(json.dumps(record) + "\n")
            result = run("--session-id", "wanted")
            self.assertEqual(result["sessions"][0]["rollout"], str(live_path))
            self.assertEqual(result["sources"]["rollout_files"], 1)

    def test_epoch_timestamp_not_replaced_by_fallback_or_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            codex = home / ".codex"
            sessions = codex / "sessions"
            sessions.mkdir(parents=True)
            project = home / "project"
            project.mkdir()
            for sid in ("epoch", "earlier", "zero-only", "fallback-zero", "float-zero"):
                (sessions / f"rollout-{sid}.jsonl").write_text(json.dumps({
                    "type": "session_meta",
                    "timestamp": "2026-05-01T00:00:00Z",
                    "payload": {"id": sid, "cwd": str(project)},
                }) + "\n", encoding="utf-8")
            rows = [
                {"session_id": "epoch", "text": "absent", "ts": None, "timestamp": -2},
                {"session_id": "epoch", "text": "blank", "ts": "", "timestamp": -1},
                {"session_id": "epoch", "text": "zero", "ts": 0, "timestamp": 100},
                {"session_id": "earlier", "text": "prior", "ts": -1},
                {"session_id": "zero-only", "text": "only", "ts": 0},
                {"session_id": "fallback-zero", "text": "fallback", "timestamp": 0},
                {"session_id": "float-zero", "text": "float", "ts": 0.0, "timestamp": 100},
            ]
            (codex / "history.jsonl").write_text(
                "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
            result = json.loads(subprocess.check_output([
                sys.executable, str(PROBE), "--home", str(home), "--cwd", str(project),
                "--include-text", "--format", "json",
            ], text=True))
            self.assertEqual([s["session_id"] for s in result["sessions"]],
                             ["epoch", "zero-only", "fallback-zero", "float-zero", "earlier"])
            sessions_by_id = {s["session_id"]: s for s in result["sessions"]}
            for sid in ("epoch", "zero-only", "fallback-zero", "float-zero"):
                self.assertEqual(sessions_by_id[sid]["updated_at"], "1970-01-01T00:00:00+00:00")
                self.assertEqual(sessions_by_id[sid]["recent"][-1]["ts"], 0)
            self.assertEqual([e["ts"] for e in sessions_by_id["epoch"]["recent"]], [-2, -1, 0])
            self.assertEqual(sessions_by_id["earlier"]["updated_at"], "1969-12-31T23:59:59+00:00")
