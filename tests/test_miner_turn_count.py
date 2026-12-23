from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MINER = ROOT / "skills/agent-session-pattern-miner/scripts/mine_agent_sessions.py"


class MinerTurnCountTest(unittest.TestCase):
    def test_claude_text_blocks_count_as_one_user_message(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            log = home / ".claude/projects/example/session.jsonl"
            log.parent.mkdir(parents=True)

            def user(content):
                return {"type": "user", "message": {"role": "user", "content": content}}

            rows = [
                user([
                    {"type": "text", "text": "review this PR"},
                    {"type": "tool_result", "content": "deploy this synthetic output"},
                    {"type": "text", "text": "review the PR tests"},
                    {"type": "text", "text": "continue the handoff"},
                ]),
                user("review another PR"),
                user([{"type": "tool_result", "content": "deploy this other output"}]),
                user([{"type": "text", "text": "  "}]),
            ]
            log.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

            completed = subprocess.run(
                [sys.executable, str(MINER), "--home", str(home), "--source", "claude", "--include-examples", "--format", "json"],
                capture_output=True, text=True, check=True,
            )
            data = json.loads(completed.stdout)
            self.assertEqual(data["totals"]["claude_user_messages"], 2)
            self.assertEqual(data["totals"]["texts"], 2)
            self.assertEqual(data["top_projects"], [{"project": "example", "messages": 2}])
            categories = {category["id"]: category for category in data["categories"]}
            self.assertEqual(categories["pr_gate_merge"]["messages"], 2)
            self.assertEqual(categories["pr_gate_merge"]["sessions"], 1)
            self.assertEqual(categories["context_resume"]["messages"], 1)
            self.assertEqual(len(categories["pr_gate_merge"]["examples"]), 2)
            self.assertIn("continue the handoff", categories["pr_gate_merge"]["examples"][0])
            self.assertNotIn("remote_deploy", categories)
            self.assertNotIn("deploy this", completed.stdout)
            candidates = {candidate["skill"]: candidate for candidate in data["candidates"]}
            self.assertEqual(candidates["github-closeout-audit"]["score"], 2)


if __name__ == "__main__":
    unittest.main()
