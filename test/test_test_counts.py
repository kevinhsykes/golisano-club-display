"""tools/check_test_counts.py: reads the counts that node --test and unittest print, and refuses a
run with fewer tests than test/expected-test-counts.json."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import check_test_counts as ctc  # noqa: E402

SPEC = "✔ a test (0.7ms)\nℹ tests 69\nℹ suites 0\nℹ pass 69\nℹ fail 0\n"
TAP = "ok 1 - a test\n1..69\n# tests 69\n# pass 69\n"
UNITTEST = "....\n----------------------------------------------------------------------\nRan 99 tests in 2.482s\n\nOK\n"


class Counts(unittest.TestCase):
    def test_reads_both_node_reporters_and_unittest(self):
        self.assertEqual(ctc.count(ctc.NODE, SPEC), 69)
        self.assertEqual(ctc.count(ctc.NODE, TAP), 69)
        self.assertEqual(ctc.count(ctc.PYTHON, UNITTEST), 99)

    def test_at_or_above_the_minimum_passes(self):
        self.assertEqual(ctc.check(SPEC, UNITTEST, {"node": 69, "python": 99}), [])
        self.assertEqual(ctc.check(SPEC, UNITTEST, {"node": 60, "python": 90}), [])

    def test_fewer_tests_fails_and_says_how_many_are_gone(self):
        problems = ctc.check(SPEC, UNITTEST.replace("Ran 99", "Ran 72"), {"node": 69, "python": 99})
        self.assertEqual(len(problems), 1)
        self.assertIn("python: 72 tests ran", problems[0])
        self.assertIn("27 test(s) are gone", problems[0])

    def test_output_without_a_count_fails(self):
        problems = ctc.check("", "", {"node": 1, "python": 1})
        self.assertEqual(len(problems), 2)
        self.assertIn("no test count found", problems[0])

    def test_committed_minimums_are_whole_numbers_above_zero(self):
        expected = json.loads(ctc.EXPECTED.read_text(encoding="utf-8"))
        for name in ("node", "python"):
            self.assertIsInstance(expected[name], int)
            self.assertGreater(expected[name], 0)

    def test_checks_workflow_runs_the_count(self):
        wf = (ROOT / ".github" / "workflows" / "checks.yml").read_text(encoding="utf-8")
        self.assertIn("tools/check_test_counts.py", wf)
        self.assertIn("shell: bash", wf, "bash with pipefail, so `| tee` keeps a failing run red")


if __name__ == "__main__":
    unittest.main()
