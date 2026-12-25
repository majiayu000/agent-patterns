from __future__ import annotations

import importlib.util
import sys
import tracemalloc
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "skills/agent-session-pattern-miner/scripts/mine_agent_sessions.py"


def load_miner():
    spec = importlib.util.spec_from_file_location("miner_text_storage", SCRIPT)
    miner = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules), patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
        sys.modules.pop("session_log_utils", None)
        spec.loader.exec_module(miner)
    return miner



class MinerTextStorageTest(unittest.TestCase):
    def test_nested_blocks_reuse_output_storage(self):
        extract_texts = load_miner().extract_texts
        blocks = [{"text": "review this PR"} for _ in range(16384)]
        row = {"message": {"content": [blocks]}}
        tracemalloc.start()
        try:
            parts = extract_texts(row, True)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(parts, ["review this PR"] * len(blocks))
        self.assertLess(peak, 180_000, f"peak extraction bytes: {peak}")

    def test_field_order_and_non_human_filter(self):
        extract_texts = load_miner().extract_texts
        row = {"payload": {"text": "payload"}, "message": ["message"],
               "thread_name": "thread", "summary": "summary", "prompt": "prompt",
               "content": [" ", {"type": "TOOL_USE", "text": "tool"}, 12,
                           {"type": "image", "content": "image"}, {"text": "visible"}],
               "input_text": "input", "text": "text"}
        self.assertEqual(extract_texts(row, True),
                         ["text", "input", "visible", "prompt", "summary", "thread", "message", "payload"])
        self.assertEqual(extract_texts(row),
                         ["text", "input", "tool", "image", "visible", "prompt", "summary", "thread", "message", "payload"])
