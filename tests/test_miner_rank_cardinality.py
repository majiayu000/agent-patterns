from __future__ import annotations

import collections
import importlib.util
import itertools
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "skills/agent-session-pattern-miner/scripts/mine_agent_sessions.py"


class MinerRankCardinalityTest(unittest.TestCase):
    def test_rank_union_preserves_overlap_and_input_sets(self):
        spec = importlib.util.spec_from_file_location("miner_rank_cardinality", SCRIPT)
        miner = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules), patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
            sys.modules.pop("session_log_utils", None)
            spec.loader.exec_module(miner)
        categories = miner.CANDIDATE_SPECS[0]["categories"]
        for active, overlap, count in itertools.product(range(1, 8), (False, True), (1, 20, 100)):
            chosen = [c for i, c in enumerate(categories) if active & (1 << i)]
            sessions = {c: {f"s{n}" for n in range(i * (0 if overlap else 40), i * (0 if overlap else 40) + 40)}
                        for i, c in enumerate(chosen)}
            projects = {c: {f"p{0 if overlap else i}"} for i, c in enumerate(chosen)}
            counts = collections.Counter({c: count for c in chosen})
            old_sessions = {c: set(v) for c, v in sessions.items()}
            old_projects = {c: set(v) for c, v in projects.items()}
            candidate = next(c for c in miner.rank_candidates(counts, sessions, projects)
                             if c["skill"] == "agent-session-pattern-miner")
            expected_sessions = 40 if overlap else 40 * len(chosen)
            expected_projects = 1 if overlap else len(chosen)
            score = count * len(chosen)
            self.assertEqual((candidate["sessions"], candidate["projects"], candidate["score"]),
                             (expected_sessions, expected_projects, score))
            self.assertEqual(candidate["confidence"], "high" if score >= 100 and expected_projects > 1
                             else "medium" if score >= 20 else "low")
            self.assertEqual(candidate["scope"], "cross-project" if expected_projects > 1 else "project-specific")
            self.assertEqual(sessions, old_sessions)
            self.assertEqual(projects, old_projects)

    def test_single_category_does_not_copy_large_identity_set(self):
        import tracemalloc

        spec = importlib.util.spec_from_file_location("miner_rank_memory", SCRIPT)
        miner = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules), patch.object(sys, "path", [str(SCRIPT.parent), *sys.path]):
            sys.modules.pop("session_log_utils", None)
            spec.loader.exec_module(miner)
        # Inputs already belong to the aggregate and are fully deduplicated.
        # Measure only ranking allocations, not constructing the fixture.
        sessions = {"threads_parallel": {str(i) for i in range(32768)}}
        projects = {"threads_parallel": {"a", "b"}}
        counts = collections.Counter({"threads_parallel": 32768})
        tracemalloc.start()
        try:
            ranked = miner.rank_candidates(counts, sessions, projects)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertEqual(ranked[0]["sessions"], 32768)
        self.assertEqual(len(sessions["threads_parallel"]), 32768)
        # A redundant set copy alone needs >1 MiB on supported CPython.
        self.assertLess(peak, 256 * 1024)
