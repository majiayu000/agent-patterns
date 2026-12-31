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
    def test_codex_repo_nested_cwds_count_as_one_project(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            codex = home / ".codex"
            sessions = codex / "sessions"
            sessions.mkdir(parents=True)
            repo = home / "repo"
            child = repo / "packages" / "one"
            child.mkdir(parents=True)
            (repo / ".git" / "worktrees" / "linked").mkdir(parents=True)
            linked = home / "linked"
            linked.mkdir()
            (linked / ".git").write_text(
                f"gitdir: {repo / '.git' / 'worktrees' / 'linked'}\n", encoding="utf-8",
            )
            (repo / ".git" / "worktrees" / "linked" / "commondir").write_text("../..\n", encoding="utf-8")
            other = home / "other"
            (other / ".git").mkdir(parents=True)
            nested_repo = repo / "independent"
            (nested_repo / ".git").mkdir(parents=True)
            plain = home / "plain-workspace"
            plain.mkdir()
            missing = home / "missing-repo"
            missing_nested = repo / "deleted-independent-repo"
            damaged = home / "damaged"
            damaged.mkdir()
            (damaged / ".git").write_text("gitdir: ../missing-repo/.git\n", encoding="utf-8")

            def add_session(name, cwd):
                (sessions / f"rollout-{name}.jsonl").write_text(json.dumps({
                    "type": "session_meta", "payload": {"id": name, "cwd": str(cwd)}
                }) + "\n", encoding="utf-8")
                with (codex / "history.jsonl").open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"session_id": name, "text": "review this PR", "ts": 1}) + "\n")

            def mine():
                result = subprocess.run(
                    [sys.executable, str(MINER), "--home", str(home), "--source", "codex", "--format", "json"],
                    capture_output=True, text=True, check=True,
                )
                data = json.loads(result.stdout)
                category = next(c for c in data["categories"] if c["id"] == "pr_gate_merge")
                candidate = next(c for c in data["candidates"] if c["skill"] == "github-closeout-audit")
                return data, category, candidate

            add_session("root", repo)
            add_session("nested", child)
            add_session("linked", linked)
            (codex / "session_index.jsonl").write_text(
                json.dumps({"id": "nested", "thread_name": "review this PR"}) + "\n", encoding="utf-8",
            )
            with self.subTest("same repository"):
                data, category, candidate = mine()
                self.assertEqual(data["top_projects"], [{"project": str(repo), "messages": 4}])
                self.assertEqual((category["messages"], category["sessions"], category["projects"]), (4, 3, 1))
                self.assertEqual(candidate["scope"], "project-specific")

            add_session("other", other)
            add_session("plain", plain)
            add_session("nested-independent", nested_repo)
            add_session("missing", missing)
            add_session("missing-nested", missing_nested)
            add_session("damaged", damaged)
            add_session("relative", "relative-workspace")
            with self.subTest("distinct and non-git projects"):
                data, category, candidate = mine()
                self.assertEqual(data["top_projects"], [
                    {"project": str(repo), "messages": 4},
                    {"project": str(other), "messages": 1},
                    {"project": str(plain), "messages": 1},
                    {"project": str(nested_repo), "messages": 1},
                    {"project": str(missing), "messages": 1},
                    {"project": str(missing_nested), "messages": 1},
                    {"project": str(damaged), "messages": 1},
                    {"project": "relative-workspace", "messages": 1},
                ])
                self.assertEqual((category["messages"], category["sessions"], category["projects"]), (11, 10, 8))
                self.assertEqual(candidate["scope"], "cross-project")

    def test_nested_claude_logs_preserve_project_and_session_spread(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)

            def write_log(relative):
                log = home / ".claude/projects" / relative
                log.parent.mkdir(parents=True, exist_ok=True)
                log.write_text(json.dumps({
                    "type": "user", "message": {"role": "user", "content": "review this PR"}
                }) + "\n", encoding="utf-8")

            def mine():
                completed = subprocess.run(
                    [sys.executable, str(MINER), "--home", str(home), "--source", "claude", "--format", "json"],
                    capture_output=True, text=True, check=True,
                )
                data = json.loads(completed.stdout)
                category = next(c for c in data["categories"] if c["id"] == "pr_gate_merge")
                candidate = next(c for c in data["candidates"] if c["skill"] == "github-closeout-audit")
                return data, category, candidate

            write_log("project-a/main.jsonl")
            write_log("project-a/main/subagents/agent-1.jsonl")
            with self.subTest("same project"):
                data, category, candidate = mine()
                self.assertEqual(data["top_projects"], [{"project": "project-a", "messages": 2}])
                self.assertEqual((category["messages"], category["sessions"], category["projects"]), (2, 2, 1))
                self.assertEqual(candidate["scope"], "project-specific")

            write_log("project-b/main/subagents/agent-1.jsonl")
            with self.subTest("same basename in another project"):
                data, category, candidate = mine()
                self.assertEqual((category["messages"], category["sessions"], category["projects"]), (3, 3, 2))
                self.assertEqual(data["top_projects"], [
                    {"project": "project-a", "messages": 2},
                    {"project": "project-b", "messages": 1},
                ])
                self.assertEqual(candidate["scope"], "cross-project")

    def test_claude_task_records_preserve_task_list_spread(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            tasks = home / ".claude/tasks"

            def write_task(relative):
                path = tasks / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps({"summary": "review this PR"}), encoding="utf-8")

            def mine():
                completed = subprocess.run(
                    [sys.executable, str(MINER), "--home", str(home), "--source", "claude", "--format", "json"],
                    capture_output=True, text=True, check=True,
                )
                data = json.loads(completed.stdout)
                category = next(c for c in data["categories"] if c["id"] == "pr_gate_merge")
                candidate = next(c for c in data["candidates"] if c["skill"] == "github-closeout-audit")
                return data, category, candidate

            write_task("list-a/1.json")
            write_task("list-a/2.json")
            with self.subTest("multiple tasks in one list"):
                data, category, candidate = mine()
                self.assertEqual(data["totals"]["claude_task_texts"], 2)
                self.assertEqual((category["messages"], category["sessions"], category["projects"]), (2, 1, 1))
                self.assertEqual(candidate["sessions"], 1)

            write_task("list-b/1.json")
            write_task("list-b/2.json")
            write_task("list-c/1.json")
            with self.subTest("same task IDs in other lists"):
                data, category, candidate = mine()
                self.assertEqual((category["messages"], category["sessions"], category["projects"]), (5, 3, 1))
                self.assertEqual(candidate["sessions"], 3)

            write_task("1.json")
            with self.subTest("legacy flat task record"):
                data, category, candidate = mine()
                self.assertEqual((category["messages"], category["sessions"], category["projects"]), (6, 4, 1))
                self.assertEqual(candidate["scope"], "project-specific")

    def test_claude_task_subject_and_description_are_one_evidence_record(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            tasks = home / ".claude/tasks/list-1"
            tasks.mkdir(parents=True)
            fixtures = [
                {"id": "1", "subject": "review this PR", "description": "review PR tests",
                 "activeForm": "deploy this", "status": "pending"},
                {"id": "2", "subject": " ", "description": "continue the handoff"},
                {"id": "3", "subject": "review another PR", "description": None},
                {"summary": "review legacy PR"},
            ]
            for i, fixture in enumerate(fixtures):
                (tasks / f"{i}.json").write_text(json.dumps(fixture), encoding="utf-8")
            completed = subprocess.run(
                [sys.executable, str(MINER), "--home", str(home), "--source", "claude",
                 "--include-examples", "--format", "json"], capture_output=True, text=True, check=True,
            )
            data = json.loads(completed.stdout)
            self.assertEqual(data["totals"]["claude_task_texts"], 4)
            categories = {c["id"]: c for c in data["categories"]}
            self.assertEqual(categories["pr_gate_merge"]["messages"], 3)
            self.assertEqual(categories["pr_gate_merge"]["sessions"], 1)
            self.assertEqual(categories["context_resume"]["messages"], 1)
            self.assertIn("review PR tests", categories["pr_gate_merge"]["examples"][0])
            self.assertNotIn("remote_deploy", categories)

    def test_claude_generated_user_rows_do_not_add_project_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            projects = home / ".claude/projects"

            def write(project, rows):
                log = projects / project / "session.jsonl"
                log.parent.mkdir(parents=True)
                log.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

            def user(content, **flags):
                return {"type": "user", "message": {"role": "user", "content": content}, **flags}

            write("project-b", [
                user("review this PR"),
                user("review another PR", isMeta=False, isCompactSummary=False),
                user("review legacy PR", isMeta="false"),
            ])
            write("project-a", [
                user("review injected PR", isMeta=True),
                user([{"type": "text", "text": "review summarized PR"}], isCompactSummary=True),
            ])
            result = subprocess.run(
                [sys.executable, str(MINER), "--home", str(home), "--source", "claude",
                 "--include-examples", "--format", "json"], capture_output=True, text=True, check=True,
            )
            data = json.loads(result.stdout)
            self.assertEqual(data["sources"]["claude"]["project_jsonl_files"], 2)
            self.assertEqual(data["totals"]["claude_user_messages"], 3)
            self.assertEqual(data["top_projects"], [{"project": "project-b", "messages": 3}])
            category = next(c for c in data["categories"] if c["id"] == "pr_gate_merge")
            self.assertEqual(category["examples"], ["review this PR", "review another PR", "review legacy PR"])
            candidate = next(c for c in data["candidates"] if c["skill"] == "github-closeout-audit")
            self.assertEqual((candidate["score"], candidate["sessions"], candidate["scope"]),
                             (3, 1, "project-specific"))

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
