#!/usr/bin/env python3
"""Fail when a test run reports fewer tests than test/expected-test-counts.json allows.

Why: on Dec 9 a redesign pass deleted 27 tests and every check stayed green. A test that is gone
cannot fail, so the checks job also counts them.

Run (the checks job does this):
  node --test test/core.test.mjs test/worker.test.mjs 2>&1 | tee node-tests.log
  python3 -m unittest discover -s test -p 'test_*.py' 2>&1 | tee python-tests.log
  python3 tools/check_test_counts.py node-tests.log python-tests.log

To lower a minimum on purpose (a test was removed for a good reason), edit
test/expected-test-counts.json in the same pull request and say why in its description.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = ROOT / "test" / "expected-test-counts.json"

# node --test prints "ℹ tests 69" (spec reporter) or "# tests 69" (TAP reporter).
NODE = re.compile(r"^(?:ℹ|#) tests (\d+)\s*$", re.MULTILINE)
# python -m unittest prints "Ran 99 tests in 2.5s".
PYTHON = re.compile(r"^Ran (\d+) tests? in ", re.MULTILINE)


def count(pattern, text):
    """The last count the run printed, or None when it printed none."""
    found = pattern.findall(text)
    return int(found[-1]) if found else None


def check(node_log, python_log, expected):
    """A list of problems; empty when both runs reached their minimum."""
    problems = []
    for name, pattern, text in (("node", NODE, node_log), ("python", PYTHON, python_log)):
        want = expected[name]
        got = count(pattern, text)
        if got is None:
            problems.append(f"{name}: no test count found in the output (did the run start?)")
        elif got < want:
            problems.append(f"{name}: {got} tests ran, but test/expected-test-counts.json expects at least {want}. "
                            f"{want - got} test(s) are gone. If that is on purpose, lower the number in "
                            "that file in this pull request and say why.")
        else:
            print(f"{name}: {got} tests ran (minimum {want})")
    return problems


def main(argv):
    if len(argv) != 2:
        raise SystemExit("usage: check_test_counts.py NODE_LOG PYTHON_LOG")
    expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
    logs = [Path(p).read_text(encoding="utf-8", errors="replace") for p in argv]
    problems = check(*logs, expected)
    if problems:
        raise SystemExit("\n".join(problems))


if __name__ == "__main__":
    main(sys.argv[1:])
