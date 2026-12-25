from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "skills/agent-session-pattern-miner/scripts/mine_agent_sessions.py"


class MinerExampleReuseTest(unittest.TestCase):
    def test_mining_redacts_each_eligible_message_once(self):
        spec = importlib.util.spec_from_file_location("miner_example_reuse", SCRIPT)
        miner = importlib.util.module_from_spec(spec)
        # Sibling skills ship different session_log_utils modules. Do not
        # leak this test's import into their test modules.
        with patch.dict(sys.modules), patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
            sys.modules.pop("session_log_utils", None)
            spec.loader.exec_module(miner)
        # The same source excerpt belongs to several categories. Redaction
        # still processes the complete source text, including a synthetic key.
        text = "review PR, publish release, skill, context, browser, docs report\napi_key=synthetic-example-only"
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            codex = home / ".codex"
            codex.mkdir()
            rows = [{"session_id": str(i), "text": text} for i in range(6)]
            (codex / "history.jsonl").write_text(
                "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8",
            )
            original = miner.redact_and_truncate
            with patch.object(miner, "redact_and_truncate", wraps=original) as redact:
                report = miner.mine(home, "codex", True, 12)
                self.assertEqual(report["totals"]["texts"], 6)
                self.assertGreater(len(report["categories"]), 3)
                for category in report["categories"]:
                    self.assertEqual(category["messages"], 6)
                    self.assertEqual(category["examples"], [original(text, 220)] * 3)
                self.assertNotIn("synthetic-example-only", json.dumps(report))
                self.assertEqual(redact.call_count, 3)
            with patch.object(miner, "redact_and_truncate", wraps=original) as redact:
                report = miner.mine(home, "codex", False, 12)
                self.assertTrue(all(not c["examples"] for c in report["categories"]))
                redact.assert_not_called()
