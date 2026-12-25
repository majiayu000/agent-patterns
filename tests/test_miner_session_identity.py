from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "skills/agent-session-pattern-miner/scripts/mine_agent_sessions.py"


class MinerSessionIdentityTest(unittest.TestCase):
    def test_one_session_key_shared_across_category_sets(self):
        spec = importlib.util.spec_from_file_location("miner_session_identity", SCRIPT)
        miner = importlib.util.module_from_spec(spec)
        # Other skills provide similarly named helper modules.
        with patch.dict(sys.modules), patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
            sys.modules.pop("session_log_utils", None)
            spec.loader.exec_module(miner)
        text = "review PR, publish release, skill, context, browser, docs report"
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            codex = home / ".codex"
            codex.mkdir()
            rows = [{"session_id": str(i), "text": text} for i in range(64)]
            rows += [{"session_id": "0", "text": text}, {"session_id": "unmatched", "text": "hello"}]
            (codex / "history.jsonl").write_text(
                "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8",
            )
            aggregate = miner.mine_codex(home, False)
            categories = miner.classify_categories(text)
            self.assertGreater(len(categories), 3)
            self.assertEqual(aggregate["totals"]["texts"], 66)
            expected = {f"codex:{i}" for i in range(64)}
            all_keys = []
            for category in categories:
                self.assertEqual(aggregate["category_counts"][category], 65)
                keys = aggregate["category_sessions"][category]
                self.assertEqual(keys, expected)
                all_keys.extend(keys)
            # Each session identity is immutable, so one object can be kept
            # by all category sets without creating duplicate strings.
            self.assertEqual(len({id(key) for key in all_keys}), 64)
