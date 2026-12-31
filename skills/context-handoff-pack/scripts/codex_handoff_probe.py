#!/usr/bin/env python3
from __future__ import annotations

import argparse
import collections
import datetime as dt
import heapq
import json
import re
from pathlib import Path
from typing import Any

from session_log_utils import (
    codex_identifier,
    iter_jsonl,
    load_codex_session_meta,
    redact_and_truncate,
    same_repository_scope,
    sanitize_output,
    utc_iso_from_timestamp,
)


SIGNALS = [
    ("verification", r"pytest|unittest|cargo test|cargo check|go test|go build|tsc --noEmit|pnpm test|npm test|验证|测试"),
    ("blocker", r"blocked|blocker|failed|failure|error|exception|报错|失败|卡住|不行"),
    ("publish", r"publish|release|push|tag|GitHub public repo|发布|推送"),
    ("runtime", r"localhost|127\.0\.0\.1|port|dev server|login|端口|启动|服务|浏览器"),
    ("handoff", r"handoff|compaction|resume|continue|继续|刚才|上下文|恢复"),
    ("github", r"GitHub|\bgh\s+|pull request|PR\s*#|issue"),
    ("skill", r"skill|SKILL\.md|Agent Patterns|沉淀"),
]
COMPILED_SIGNALS = [(name, re.compile(pattern, re.IGNORECASE | re.DOTALL)) for name, pattern in SIGNALS]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Probe local Codex records for context handoff evidence.")
    parser.add_argument("--home", default=str(Path.home()), help="Home directory containing .codex")
    parser.add_argument("--cwd", default=str(Path.cwd()), help="Workspace cwd to match against Codex session metadata")
    parser.add_argument(
        "--session-id",
        help="Limit to one Codex session id (skips repository-scope filtering so the named session is returned even when --cwd is in a different repo)",
    )
    parser.add_argument("--limit", type=int, default=8, help="Recent sessions to show")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--include-text", action="store_true", help="Include short redacted user text excerpts")
    args = parser.parse_args(argv)

    result = probe(Path(args.home).expanduser(), args.cwd, args.session_id, args.limit, args.include_text)
    if args.format == "json":
        print(json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True))
    else:
        print_probe_text(result)
    return 0


def probe(home: Path, cwd: str, session_id: str | None, limit: int, include_text: bool) -> dict[str, Any]:
    codex = home / ".codex"
    history_path = codex / "history.jsonl"
    index_path = codex / "session_index.jsonl"
    rollout_paths = sorted((codex / "sessions").glob("**/rollout-*.jsonl"))
    meta = load_codex_session_meta(rollout_paths)
    # Codex moves archived sessions out of the active sessions directory.
    # Only inspect an archive candidate for an explicitly named session,
    # keeping ordinary repository probes and active-session precedence intact.
    if session_id and session_id not in meta:
        archive_paths = sorted(
            path for path in (codex / "archived_sessions").glob("rollout-*.jsonl")
            if path.name.endswith(f"-{session_id}.jsonl")
        )
        rollout_paths.extend(archive_paths)
        archived = load_codex_session_meta(archive_paths)
        if session_id in archived:
            meta[session_id] = archived[session_id]
    events: dict[str, SessionEvidence] = {}
    scope_matches: dict[str, bool] = {}

    for row in iter_jsonl(history_path):
        sid = codex_identifier(row.get("session_id"))
        if not sid:
            continue
        if session_id and sid != session_id:
            continue
        session_cwd = meta.get(sid, {}).get("cwd", "")
        # Explicit --session-id lookups bypass repository-scope filtering so operators
        # can recover a named session even when --cwd is in a different repo.
        if not session_id:
            if not cwd or not session_cwd:
                continue
            if session_cwd not in scope_matches:
                scope_matches[session_cwd] = same_repository_scope(session_cwd, cwd)
            if not scope_matches[session_cwd]:
                continue
        text = row.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        if sid not in events:
            events[sid] = SessionEvidence(include_text)
        events[sid].add(history_timestamp(row), text)

    # A named rollout can be recovered even when its history rows are absent
    # (for example, after a local history reset). Keep the evidence honest:
    # metadata alone supplies the location, not inferred history or signals.
    if session_id and session_id in meta:
        events.setdefault(session_id, SessionEvidence(include_text))

    # Select session identities before creating summaries and recent-row
    # lists. For a small positive limit, keep only that many ordering keys;
    # retain the existing negative-limit slicing and stable timestamp ties.
    def updated_at(sid: str) -> str:
        return events[sid].latest or meta.get(sid, {}).get("timestamp", "")

    def order_key(sid: str) -> dt.datetime:
        evidence = events[sid]
        # SessionEvidence already parsed the timestamp that it retained.
        # Only the metadata fallback needs a fresh ordering key.
        if evidence.latest:
            return evidence.latest_key
        return chronological_key(meta.get(sid, {}).get("timestamp", ""))

    if limit >= 0:
        selected_ids = heapq.nlargest(limit, events, key=order_key)
    else:
        selected_ids = sorted(events, key=order_key, reverse=True)[:limit]

    selected = []
    for sid in selected_ids:
        evidence = events[sid]
        meta_row = meta.get(sid, {})
        selected.append(
            {
                "session_id": sid,
                "cwd": meta_row.get("cwd", ""),
                "rollout": meta_row.get("path", ""),
                "updated_at": updated_at(sid),
                "history_rows": evidence.count,
                "signals": dict(evidence.signals.most_common()),
                "thread_title": None,
                "recent": [entry[2] for entry in sorted(evidence.recent)],
            }
        )

    # Titles are only returned for visible sessions with text enabled.
    if include_text and selected:
        titles = load_titles(index_path, {item["session_id"] for item in selected})
        for item in selected:
            title = titles.get(item["session_id"])
            if title:
                item["thread_title"] = redact_and_truncate(title, 240)
    result = {
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "cwd": cwd,
        "codex_home": str(codex),
        "sources": {
            "history": str(history_path),
            "session_index": str(index_path),
            "rollout_files": len(rollout_paths),
            "session_meta": len(meta),
        },
        "matching_sessions": len(events),
        "sessions": selected,
    }
    return sanitize_output(result)


def load_titles(path: Path, session_ids: set[str] | None = None) -> dict[str, str]:
    titles: dict[str, str] = {}
    for row in iter_jsonl(path):
        sid = codex_identifier(row.get("id"))
        title = row.get("thread_name")
        if (sid and (session_ids is None or sid in session_ids)
                and isinstance(title, str) and title.strip()):
            titles[sid] = title
    return titles


def classify_probe_signals(text: str) -> list[str]:
    return [name for name, regex in COMPILED_SIGNALS if regex.search(text)]


def history_timestamp(row: dict[str, Any]) -> Any:
    # The Unix epoch is valid evidence, rather than a missing timestamp.
    for key in ("ts", "timestamp"):
        value = row.get(key)
        if value or (type(value) in (int, float) and value == 0):
            return value
    return ""


def chronological_key(value: str) -> dt.datetime:
    """Compare instants, not timestamp spellings; unknown values sort last."""
    try:
        # Python 3.10 needs UTC's explicit offset and fixed fractional precision.
        if value.endswith("Z"):
            value = value[:-1] + "+00:00"
        value = re.sub(r"(?<=\d{2}:\d{2}:\d{2})\.(\d+)", lambda m: "." + m[1][:6].ljust(6, "0"), value)
        stamp = dt.datetime.fromisoformat(value)
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=dt.timezone.utc)
        return stamp.astimezone(dt.timezone.utc)
    except (ValueError, OverflowError):
        return dt.datetime.min.replace(tzinfo=dt.timezone.utc)


class SessionEvidence:
    """Keep the history totals and at most three redacted recent rows."""

    def __init__(self, include_text: bool) -> None:
        self.include_text = include_text
        self.count = 0
        self.signals: collections.Counter[str] = collections.Counter()
        self.latest = ""
        self.latest_key = dt.datetime.min.replace(tzinfo=dt.timezone.utc)
        self.recent: list[tuple[dt.datetime, int, dict[str, Any]]] = []

    def add(self, value: Any, text: str) -> None:
        index = self.count
        self.count += 1
        signals = classify_probe_signals(text)
        self.signals.update(signals)
        present = value is not None and value != ""
        if not present and not self.include_text:
            return
        stamp = utc_iso_from_timestamp(value)
        key = chronological_key(stamp)
        # Prefer the last history row on equal timestamps, including unknown
        # timestamp keys. Keep only nonempty timestamps for the summary.
        if present and key >= self.latest_key:
            self.latest, self.latest_key = stamp, key
        if not self.include_text:
            return
        if len(self.recent) == 3 and (key, index) <= self.recent[0][:2]:
            return
        # No unredacted text is retained, and rows which cannot appear in
        # the recent excerpts need not be redacted or copied.
        entry = (key, index, {
            "ts": value, "signals": signals,
            "text": redact_and_truncate(text, 240),
        })
        if len(self.recent) < 3:
            heapq.heappush(self.recent, entry)
        else:
            heapq.heapreplace(self.recent, entry)


def print_probe_text(result: dict[str, Any]) -> None:
    print("Codex handoff probe")
    print(f"cwd: {result['cwd']}")
    print(f"matching_sessions: {result['matching_sessions']}")
    print(f"rollout_files: {result['sources']['rollout_files']}")
    for session in result["sessions"]:
        signals = ", ".join(f"{key}:{value}" for key, value in session["signals"].items()) or "none"
        print("")
        print(f"- session: {session['session_id']}")
        print(f"  cwd: {session['cwd'] or 'unknown'}")
        print(f"  updated_at: {session['updated_at'] or 'unknown'}")
        print(f"  history_rows: {session['history_rows']}")
        print(f"  signals: {signals}")
        if session.get("rollout"):
            print(f"  rollout: {session['rollout']}")
        if session.get("thread_title"):
            print(f"  title: {session['thread_title']}")
        for row in session.get("recent", []):
            print(f"  recent: {row.get('text')}")


if __name__ == "__main__":
    raise SystemExit(main())
