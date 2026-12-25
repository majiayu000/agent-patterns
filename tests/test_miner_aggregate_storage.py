from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "skills/agent-session-pattern-miner/scripts/mine_agent_sessions.py"


class MinerAggregateStorageTest(unittest.TestCase):
    def test_first_source_aggregate_reused(self):
        spec = importlib.util.spec_from_file_location("miner_aggregate_storage", SCRIPT)
        miner = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules), patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
            sys.modules.pop("session_log_utils", None)
            spec.loader.exec_module(miner)
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            codex = home / ".codex"
            codex.mkdir()
            (codex / "history.jsonl").write_text(
                json.dumps({"session_id": "a", "text": "review PR and docs"}) + "\n",
                encoding="utf-8",
            )
            projects = home / ".claude" / "projects" / "sample"
            projects.mkdir(parents=True)
            (projects / "session.jsonl").write_text(
                json.dumps({"type": "user", "message": {"role": "user", "content": "review PR and docs"}}) + "\n",
                encoding="utf-8",
            )
            for source, texts, expected_merges in (("codex", 1, 0), ("claude", 1, 0), ("both", 2, 1)):
                with self.subTest(source=source):
                    with patch.object(miner, "merge_aggregate", wraps=miner.merge_aggregate) as merge:
                        result = miner.mine(home, source, True, 12)
                    self.assertEqual(result["totals"]["texts"], texts)
                    docs = next(row for row in result["categories"] if row["id"] == "docs_report")
                    self.assertEqual(docs["messages"], texts)
                    self.assertEqual(docs["sessions"], texts)
                    self.assertEqual(docs["projects"], texts)
                    self.assertEqual(docs["examples"], ["review PR and docs"] * texts)
                    self.assertEqual(merge.call_count, expected_merges)
