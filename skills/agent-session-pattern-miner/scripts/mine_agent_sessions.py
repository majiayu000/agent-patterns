#!/usr/bin/env python3
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

from session_log_utils import (
    codex_identifier, common_git_dir, discover_git_root, iter_jsonl, load_codex_session_meta,
    record_file_errors, redact_and_truncate, sanitize_output,
)


CATEGORY_SPECS = [
    ("threads_parallel", r"threads|parallel|worktree|multi.*agent|sub.?agent|并行|多.*agent|子agent"),
    ("feature_audit", r"go over every feature|feature inventory|user story|每个功能|所有功能|用户故事"),
    ("start_latest", r"update.*latest.*start|start.*latest|更新.*最新.*启动|启动.*最新|拉.*最新.*启动"),
    ("pr_gate_merge", r"merge-ready|merge ready|pr gate|review.*PR|PR.*review|能不能\s*merge|可以\s*merge|合并"),
    ("issue_closeout", r"issue.*fixed|close issue|fixed.*issue|真的修好|关闭\s*issue|这个 issue|修好了吗"),
    ("publish_release", r"publish|release|tag|public repo|GitHub public repo|发布|推送"),
    ("skill_creation", r"skill|SKILL\.md|Agent Patterns|agent patterns|做成.*skill|创建.*skill|沉淀|更新skill"),
    ("context_resume", r"handoff|compaction|resume|context|刚才|继续|之前|上下文|恢复|接着"),
    ("runtime_debug", r"localhost|127\.0\.0\.1|port|dev server|login|端口|启动|页面|浏览器|僵尸进程|服务"),
    ("memory_remem", r"remem|memory|记忆|召回|\bmem\b"),
    ("x_looper_content", r"looper|x-reply|reply queue|tweet|twitter|\bX\b|小红书|post"),
    ("prd_spec_arch", r"\bPRD\b|spec|design doc|roadmap|需求|产品|技术方案|方案|架构"),
    ("repo_onboarding", r"这个库|这个目录|这个 repo|有什么用|看下.*目录|看下.*库|readme|repo"),
    ("browser_chrome", r"chrome|browser|DevTools|playwright|screenshot|浏览器"),
    ("remote_deploy", r"\bssh\b|deploy|tunnel|服务器|VPS|远程|部署"),
    ("docs_report", r"Lark|wiki|docs|report|slides|ppt|pdf|excel|spreadsheet|飞书|文档|报告"),
    ("visual_media", r"image|video|screenshot|App Store|seedance|kling|VSR|SR|图片|视频"),
    ("config_logs", r"config\.toml|hooks\.json|logs_2\.sqlite|settings|popup|日志"),
    ("github_ops", r"GitHub|\bgh\s+|PR\s*#|repo create|pull request|issues?"),
]

CANDIDATE_SPECS = [
    {
        "skill": "agent-session-pattern-miner",
        "action": "new-skill",
        "categories": ["skill_creation", "repo_onboarding", "context_resume"],
        "risk_level": "medium",
        "reason": "The user repeatedly asks to inspect agent history and turn recurring work into reusable skills.",
    },
    {
        "skill": "context-handoff-pack",
        "action": "enhance-existing",
        "categories": ["context_resume"],
        "risk_level": "medium",
        "reason": "Resume and compaction requests need source-specific reconstruction from local session records.",
    },
    {
        "skill": "repo-publish-gate",
        "action": "new-skill",
        "categories": ["publish_release", "github_ops"],
        "risk_level": "high",
        "reason": "Publishing requires clean worktree, tests, remote visibility, tags, and live verification.",
    },
    {
        "skill": "github-closeout-audit",
        "action": "new-skill",
        "categories": ["pr_gate_merge", "issue_closeout", "github_ops"],
        "risk_level": "high",
        "reason": "PR and issue closeout work needs live GitHub, CI, review-thread, and remote SHA evidence.",
    },
    {
        "skill": "local-runtime-doctor",
        "action": "new-skill",
        "categories": ["runtime_debug", "browser_chrome", "config_logs"],
        "risk_level": "medium",
        "reason": "Local app failures recur around ports, browser state, services, logs, and runtime drift.",
    },
    {
        "skill": "multi-agent-lane-map",
        "action": "new-skill",
        "categories": ["threads_parallel"],
        "risk_level": "medium",
        "reason": "Parallel agent work needs explicit lane ownership, verification, and mergeback rules.",
    },
    {
        "skill": "repo-meaning-quickscan",
        "action": "new-skill",
        "categories": ["repo_onboarding"],
        "risk_level": "low",
        "reason": "Repository orientation requests recur and benefit from a compact evidence-first scan.",
    },
]

COMPILED_CATEGORIES = [(name, re.compile(pattern, re.IGNORECASE | re.DOTALL)) for name, pattern in CATEGORY_SPECS]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mine local agent session records into workflow-pattern candidates.")
    parser.add_argument("--home", default=str(Path.home()), help="Home directory containing .codex and .claude")
    parser.add_argument("--source", choices=["codex", "claude", "both"], default="both")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--include-examples", action="store_true", help="Include short redacted source excerpts")
    parser.add_argument("--limit-projects", type=int, default=12)
    args = parser.parse_args(argv)

    home = Path(args.home).expanduser()
    result = mine(home, args.source, args.include_examples, args.limit_projects)
    if args.format == "json":
        print(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True))
    else:
        print_mining_text(result)
    return 0


def mine(home: Path, source: str, include_examples: bool, limit_projects: int) -> dict[str, Any]:
    # Each miner returns a fresh aggregate owned by this invocation. Reuse
    # the first source directly rather than copying all of its sets/counters.
    if source in {"codex", "both"}:
        aggregate = mine_codex(home, include_examples)
        if source == "both":
            merge_aggregate(aggregate, mine_claude(home, include_examples), reuse_sets=True)
    elif source == "claude":
        aggregate = mine_claude(home, include_examples)
    else:
        aggregate = empty_aggregate()

    categories = []
    for name, count in aggregate["category_counts"].most_common():
        categories.append(
            {
                "id": name,
                "messages": count,
                "sessions": len(aggregate["category_sessions"][name]),
                "projects": len(aggregate["category_projects"][name]),
                "examples": aggregate["examples"].get(name, []),
            }
        )

    candidates = rank_candidates(
        aggregate["category_counts"],
        aggregate["category_sessions"],
        aggregate["category_projects"],
    )
    result = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "home": str(home),
        "sources": aggregate["sources"],
        "totals": dict(aggregate["totals"]),
        "categories": categories,
        "candidates": candidates,
        "top_projects": [{"project": project, "messages": count} for project, count in aggregate["project_counts"].most_common(limit_projects)],
    }
    return sanitize_output(result)


def empty_aggregate() -> dict[str, Any]:
    return {
        "sources": {},
        "totals": collections.Counter(),
        "category_counts": collections.Counter(),
        "category_sessions": collections.defaultdict(set),
        "category_projects": collections.defaultdict(set),
        "project_counts": collections.Counter(),
        "examples": collections.defaultdict(list),
    }


def merge_aggregate(target: dict[str, Any], source: dict[str, Any], *, reuse_sets: bool = False) -> None:
    """Reuse source-only identity sets only when the caller gives up ownership of source."""
    target["sources"].update(source["sources"])
    target["totals"].update(source["totals"])
    target["category_counts"].update(source["category_counts"])
    target["project_counts"].update(source["project_counts"])
    for field in ("category_sessions", "category_projects"):
        groups = target[field]
        for key, identities in source[field].items():
            if reuse_sets and key not in groups:
                groups[key] = identities
            else:
                groups[key].update(identities)
    for key, values in source["examples"].items():
        target["examples"][key].extend(values)


def codex_project_identity(cwd: str) -> str:
    """Group working directories by repository when local Git metadata is available."""
    if not cwd:
        return "unknown"
    try:
        path = Path(cwd).expanduser()
        if not path.is_absolute() or not path.is_dir():
            return cwd
        root = discover_git_root(path.resolve())
        if root is not None:
            try:
                git_dir = common_git_dir(root)
                # Normal linked worktrees share the main checkout's .git directory.
                if git_dir.name == ".git" and git_dir.is_dir():
                    return str(git_dir.parent)
            except (OSError, RuntimeError, ValueError):
                pass
            return str(root)
    except (OSError, RuntimeError, ValueError):
        pass
    # Historical or non-Git cwd labels remain unchanged.
    return cwd


def mine_codex(home: Path, include_examples: bool) -> dict[str, Any]:
    agg = empty_aggregate()
    codex = home / ".codex"
    history_path = codex / "history.jsonl"
    index_path = codex / "session_index.jsonl"
    rollout_paths = sorted((codex / "sessions").glob("**/rollout-*.jsonl"))
    file_errors: dict[str, int] = {}
    session_meta = load_codex_session_meta(rollout_paths, file_errors=file_errors)
    project_by_cwd: dict[str, str] = {}

    def project_for(session_id: str) -> str:
        cwd = session_meta.get(session_id, {}).get("cwd") or ""
        if cwd not in project_by_cwd:
            project_by_cwd[cwd] = codex_project_identity(cwd)
        return project_by_cwd[cwd]

    agg["sources"]["codex"] = {
        "history": str(history_path),
        "session_index": str(index_path),
        "history_available": history_path.is_file(),
        "session_index_available": index_path.is_file(),
        "rollouts_available": (codex / "sessions").is_dir(),
        "rollout_files": len(rollout_paths),
        "session_meta": len(session_meta),
        "available": codex.exists(),
    }
    for row in iter_jsonl(history_path, file_errors=file_errors):
        text = row.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        session_id = codex_identifier(row.get("session_id")) or "codex-history"
        project = project_for(session_id)
        add_text(agg, "codex", session_id, project, text, include_examples)
        agg["totals"]["codex_history_rows"] += 1

    for row in iter_jsonl(index_path, file_errors=file_errors):
        title = row.get("thread_name")
        if not isinstance(title, str) or not title.strip():
            continue
        session_id = codex_identifier(row.get("id")) or "codex-thread"
        project = project_for(session_id)
        add_text(agg, "codex", session_id, project, title, include_examples)
        agg["totals"]["codex_thread_titles"] += 1
    if file_errors:
        agg["sources"]["codex"]["file_errors"] = file_errors
    return agg


def mine_claude(home: Path, include_examples: bool) -> dict[str, Any]:
    agg = empty_aggregate()
    claude = home / ".claude"
    projects_root = claude / "projects"
    project_files = sorted(projects_root.glob("**/*.jsonl"))
    tasks_root = claude / "tasks"
    task_files = sorted(tasks_root.glob("**/*.json"))
    agg["sources"]["claude"] = {
        "project_jsonl_files": len(project_files),
        "task_json_files": len(task_files),
        "projects_available": projects_root.is_dir(),
        "tasks_available": tasks_root.is_dir(),
        "available": claude.exists(),
    }
    file_errors: dict[str, int] = {}
    for path in project_files:
        relative = path.relative_to(projects_root)
        # Nested subagent logs belong to the enclosing project, not the
        # immediate "subagents" directory. Their filenames can repeat.
        project = relative.parts[0] if len(relative.parts) > 1 else projects_root.name
        session_id = relative.as_posix()
        for row in iter_jsonl(path, file_errors=file_errors):
            if not is_user_record(row):
                continue
            # One user record can split its message across multiple text blocks.
            # Classify the complete human message once, not each block separately.
            parts = extract_texts(row, skip_non_human_content=True)
            if parts:
                add_text(agg, "claude", session_id, project, "\n".join(parts), include_examples)
                agg["totals"]["claude_user_messages"] += 1
    for path in task_files:
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig", errors="replace"))
        except (OSError, ValueError, RecursionError) as exc:
            record_file_errors(file_errors, {type(exc).__name__})
            agg["totals"]["claude_task_parse_errors"] += 1
            continue
        relative = path.relative_to(tasks_root)
        # A task ID is local to its task list; multiple tasks from one list
        # do not establish independent session spread. Preserve flat records.
        if len(relative.parts) > 1:
            evidence_id = f"list:{relative.parts[0]}"
        else:
            evidence_id = f"flat:{path.stem}"
        for text in extract_task_texts(data):
            add_text(agg, "claude-task", evidence_id, "claude-tasks", text, include_examples)
            agg["totals"]["claude_task_texts"] += 1
    if file_errors:
        agg["sources"]["claude"]["file_errors"] = file_errors
    return agg


def extract_task_texts(data: Any) -> list[str]:
    # Claude Task records carry a subject and description, not conversation
    # content. Treat them as one evidence record rather than two messages.
    if isinstance(data, dict):
        parts = [
            value for key in ("subject", "description")
            if isinstance(value := data.get(key), str) and value.strip()
        ]
        if parts:
            return ["\n".join(parts)]
    # Preserve the existing extraction for legacy task record shapes.
    return extract_texts(data)


def add_text(agg: dict[str, Any], source: str, session_id: str, project: str, text: str, include_examples: bool) -> None:
    agg["totals"]["texts"] += 1
    agg["project_counts"][project] += 1
    categories = classify_categories(text)
    if not categories:
        return
    session_key = f"{source}:{session_id}"
    excerpt = None
    for category in categories:
        agg["category_counts"][category] += 1
        agg["category_sessions"][category].add(session_key)
        agg["category_projects"][category].add(project)
        if include_examples and len(agg["examples"][category]) < 3:
            if excerpt is None:
                excerpt = redact_and_truncate(text, 220)
            agg["examples"][category].append(excerpt)


def classify_categories(text: str) -> list[str]:
    return [name for name, regex in COMPILED_CATEGORIES if regex.search(text)]


def distinct_count(groups: dict[str, set[str]], categories: list[str]) -> int:
    # A candidate with one matching category already has a deduplicated set.
    # Borrow it for counting instead of copying potentially large identities.
    first = groups[categories[0]]
    if len(categories) == 1:
        return len(first)
    return len(first.union(*(groups[category] for category in categories[1:])))


def rank_candidates(
    counts: collections.Counter[str],
    sessions: dict[str, set[str]],
    projects: dict[str, set[str]],
) -> list[dict[str, Any]]:
    candidates = []
    for spec in CANDIDATE_SPECS:
        evidence = []
        score = 0
        matched_categories: list[str] = []
        for category in spec["categories"]:
            category_count = counts.get(category, 0)
            if category_count:
                evidence.append(
                    {
                        "category": category,
                        "messages": category_count,
                        "sessions": len(sessions[category]),
                        "projects": len(projects[category]),
                    }
                )
                score += category_count
                matched_categories.append(category)
        if not evidence:
            continue
        session_count = distinct_count(sessions, matched_categories)
        project_count = distinct_count(projects, matched_categories)
        confidence = "high" if score >= 100 and session_count >= 40 else "medium" if score >= 20 else "low"
        scope = "cross-project" if project_count > 1 else "project-specific"
        if scope == "project-specific" and confidence == "high":
            confidence = "medium"
        candidates.append(
            {
                "skill": spec["skill"],
                "action": spec["action"],
                "score": score,
                "sessions": session_count,
                "projects": project_count,
                "scope": scope,
                "confidence": confidence,
                "risk_level": spec["risk_level"],
                "evidence": evidence,
                "reason": spec["reason"],
            }
        )
    return sorted(candidates, key=lambda item: (item["confidence"] == "high", item["score"]), reverse=True)


def is_user_record(row: dict[str, Any]) -> bool:
    # Claude can store injected context and compaction summaries under
    # the user role. Neither represents a new request from the user.
    if row.get("isMeta") is True or row.get("isCompactSummary") is True:
        return False
    role = row.get("role")
    message = row.get("message") if isinstance(row.get("message"), dict) else {}
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    role = role or message.get("role") or payload.get("role")
    row_type = str(row.get("type") or payload.get("type") or "")
    return role == "user" or row_type in {"user", "human"} or row_type.endswith("user_message")


def extract_texts(value: Any, skip_non_human_content: bool = False) -> list[str]:
    texts: list[str] = []
    collect_texts(value, skip_non_human_content, texts)
    return texts


def collect_texts(node: Any, skip_non_human_content: bool, texts: list[str]) -> None:
    if isinstance(node, str):
        if node.strip():
            texts.append(node)
    elif isinstance(node, list):
        for item in node:
            collect_texts(item, skip_non_human_content, texts)
    elif isinstance(node, dict):
        content_type = str(node.get("type") or "").lower()
        if skip_non_human_content and content_type in {"tool_result", "tool_use", "image", "document"}:
            return
        for key in ("text", "input_text", "content", "prompt", "summary", "thread_name", "message", "payload"):
            if key in node:
                collect_texts(node[key], skip_non_human_content, texts)


def print_mining_text(result: dict[str, Any]) -> None:
    totals = result["totals"]
    print("Agent session pattern mining")
    print(f"home: {result['home']}")
    print(f"texts: {totals.get('texts', 0)}")
    print("")
    print("Sources (path presence)")
    source_labels = {
        "codex": (
            ("history_available", "Codex history"),
            ("session_index_available", "Codex session index"),
            ("rollouts_available", "Codex rollouts"),
        ),
        "claude": (("projects_available", "Claude projects"), ("tasks_available", "Claude tasks")),
    }
    for name, source in result["sources"].items():
        for field, label in source_labels[name]:
            print(f"- {label}: {'present' if source[field] else 'unavailable'}")
        if errors := source.get("file_errors"):
            counts = ", ".join(f"{kind}={errors[kind]}" for kind in sorted(errors) if kind != "files")
            unit = "file" if errors["files"] == 1 else "files"
            print(f"- {name}: partial scan ({errors['files']} {unit}; {counts})")
    print("")
    print("Top categories")
    for category in result["categories"][:15]:
        print(f"- {category['id']}: {category['messages']} messages, {category['sessions']} sessions")
    print("")
    print("Candidate actions")
    for candidate in result["candidates"][:10]:
        print(
            f"- {candidate['skill']} ({candidate['action']}): "
            f"score {candidate['score']}, {candidate['sessions']} sessions, {candidate['confidence']} confidence"
        )
    print("")
    print("Top projects")
    for item in result["top_projects"]:
        print(f"- {item['messages']}: {item['project']}")


if __name__ == "__main__":
    raise SystemExit(main())
