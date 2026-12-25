"""History summaries retain counts and only the newest three excerpts."""
import importlib.util
import json
import sys
import tempfile
import tracemalloc
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'skills/context-handoff-pack/scripts/codex_handoff_probe.py'


class HandoffEventStorage(unittest.TestCase):
    def test_large_history_with_bounded_event_storage(self):
        spec = importlib.util.spec_from_file_location('handoff_event_storage', SCRIPT)
        probe = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules), patch.object(sys, 'path', [str(SCRIPT.parent), *sys.path]):
            sys.modules.pop('session_log_utils', None)
            spec.loader.exec_module(probe)
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            codex = home / '.codex'
            codex.mkdir()
            n = 8192
            with (codex / 'history.jsonl').open('w', encoding='utf-8') as f:
                for i in range(n):
                    f.write(json.dumps({'session_id': 'synthetic', 'ts': i % 5,
                                        'text': f'pytest failed example {i}'}) + '\n')
            for include in (False, True):
                with self.subTest(include_text=include):
                    tracemalloc.start()
                    try:
                        result = probe.probe(home, str(home), 'synthetic', 1, include)
                        _, peak = tracemalloc.get_traced_memory()
                    finally:
                        tracemalloc.stop()
                    session, = result['sessions']
                    self.assertEqual(session['history_rows'], n)
                    self.assertEqual(session['signals'], {'verification': n, 'blocker': n})
                    self.assertEqual(session['updated_at'], '1970-01-01T00:00:04+00:00')
                    self.assertEqual([r['text'] for r in session['recent']],
                        [f'pytest failed example {i}' for i in (8179, 8184, 8189)] if include else [])
                    print(f'include_text={include}, peak={peak}')
                    self.assertLess(peak, 512 * 1024)
