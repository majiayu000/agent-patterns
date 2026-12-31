"""Large multiline descriptions need not rescan their accumulating prefix."""
import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch


script = Path(__file__).resolve().parents[1] / "skills/agent-patterns/scripts/pattern_tool.py"
spec = importlib.util.spec_from_file_location("pattern_tool_scan_work", script)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class DescriptionScanWork(unittest.TestCase):
    def test_double_quoted_continuations_scan_only_linear_input(self):
        fragments = ['segment %04d with ordinary words' % i for i in range(300)]
        source = '---\nname: example\ndescription: "' + '\n  '.join(fragments) + '" # outside\n---\n'
        work = []
        fullmatch = tool.re.fullmatch

        def observe(pattern, text, *args, **kwargs):
            work.append(len(text))
            return fullmatch(pattern, text, *args, **kwargs)

        with patch.object(tool.re, "fullmatch", observe):
            result = tool.parse_frontmatter(source)
        self.assertEqual(result, {"name": "example", "description": " ".join(fragments)})
        print(f"metadata regex input chars: {sum(work)}; source chars: {len(source)}")
        self.assertLess(sum(work), 12 * len(source))

    def test_continuation_boundaries_keep_existing_spacing_and_escaping(self):
        fixtures = [
            ('"alpha\\\n  beta"', 'alphabeta'),
            ('"alpha\\\\\n  beta"', 'alpha\\ beta'),
            ('"alpha\\\n\n  beta"', 'alpha beta'),
            ('"alpha\\\n  \\\n  beta"', 'alphabeta'),
            ('"alpha\\\\\\\n  beta"', 'alpha\\beta'),
            ('"alpha\n  beta \\"gamma\\"" # not text', 'alpha beta "gamma"'),
            ('"alpha\\ \n  beta"', 'alpha  beta'),
            ('"alpha\\\t\n  beta"', 'alpha\t beta'),
            ('"alpha\\\\  \n  beta"', 'alpha\\ beta'),
            ('"alpha\\\\\\  \n  beta"', 'alpha\\  beta'),
        ]
        for source, expected in fixtures:
            with self.subTest(source=source):
                text = '---\nname: example\ndescription: ' + source + '\nother: tail\n---\n'
                self.assertEqual(tool.parse_frontmatter(text), {
                    'name': 'example', 'description': expected, 'other': 'tail',
                })
