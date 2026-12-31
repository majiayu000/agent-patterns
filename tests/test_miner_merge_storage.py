"""Combined mining should not duplicate Claude-only identity sets."""
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "skills/agent-session-pattern-miner/scripts/mine_agent_sessions.py"


def load_miner():
    spec = importlib.util.spec_from_file_location("miner_merge_storage", SCRIPT)
    miner = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules), patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
        sys.modules.pop("session_log_utils", None)
        spec.loader.exec_module(miner)
    return miner


class MinerMergeStorageTest(unittest.TestCase):
    def test_combined_cli_reuses_only_second_source_exclusive_sets(self):
        miner = load_miner()
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            codex = home / ".codex"
            codex.mkdir()
            (codex / "history.jsonl").write_text(
                json.dumps({"session_id": "a", "text": "docs"}) + "\n", encoding="utf-8"
            )
            for project in ("unknown", "other"):
                folder = home / ".claude/projects" / project
                folder.mkdir(parents=True)
                (folder / "a.jsonl").write_text(
                    json.dumps({"type": "user", "content": "docs parallel"}) + "\n", encoding="utf-8"
                )

            output = io.StringIO()
            with patch.object(miner, "merge_aggregate", wraps=miner.merge_aggregate) as merge, redirect_stdout(output):
                self.assertEqual(miner.main(["--home", tmp, "--source", "both", "--format", "json",
                                             "--include-examples"]), 0)
            rows = {row["id"]: row for row in json.loads(output.getvalue())["categories"]}
            self.assertEqual(rows["docs_report"], {
                "id": "docs_report", "messages": 3, "sessions": 3, "projects": 2,
                "examples": ["docs", "docs parallel", "docs parallel"],
            })
            self.assertEqual(rows["threads_parallel"], {
                "id": "threads_parallel", "messages": 2, "sessions": 2, "projects": 2,
                "examples": ["docs parallel", "docs parallel"],
            })
            combined, claude = merge.call_args.args
            for field in ("category_sessions", "category_projects"):
                with self.subTest(field=field):
                    self.assertIsNot(combined[field]["docs_report"], claude[field]["docs_report"])
                    self.assertIs(combined[field]["threads_parallel"], claude[field]["threads_parallel"])

    def test_default_merge_keeps_independent_sets(self):
        miner = load_miner()
        left, right = miner.empty_aggregate(), miner.empty_aggregate()
        miner.add_text(right, "claude", "sid", "project", "parallel", False)
        miner.merge_aggregate(left, right)
        for field in ("category_sessions", "category_projects"):
            left[field]["threads_parallel"].clear()
            self.assertEqual(len(right[field]["threads_parallel"]), 1)
