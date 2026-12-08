"""Smoke tests for the solver contract and mutation result classification."""
from pathlib import Path
import sys
import tempfile
import unittest

from check_models import CONTROLS, EXPECTED_WITNESSES, SCOPES, verify
from mutations import MUTATIONS, ROOT, process


class ToolTests(unittest.TestCase):
    def test_solver_matrix(self):
        report = verify()
        rows = {row["query"]: row for row in report["checks"]}
        self.assertEqual(len(rows), len(report["checks"]))
        self.assertEqual(report["rules"], sum(map(len, SCOPES.values())))
        self.assertTrue(all(row["result"] == row["expected"] for row in rows.values()))
        for rule in EXPECTED_WITNESSES:
            self.assertTrue(rows[f"{rule}/violation"]["witness"])
        for controls in CONTROLS.values():
            for rule, number in controls:
                with self.subTest(rule=rule):
                    self.assertTrue(rows[f"{rule}/negative-{number}"]["witness"])

    def test_r3_fix_comment_rule_and_negative_control(self):
        rows = {row["query"]: row for row in verify(fix=True)["checks"]}
        self.assertTrue(all(row["result"] == row["expected"] for row in rows.values()))
        self.assertEqual(rows["I16/violation"]["result"], "unsat")
        self.assertTrue(rows["I16/negative-5"]["witness"])
        self.assertTrue(rows["I14/violation"]["witness"])

    def test_mutation_selectors_are_unique_and_match_base(self):
        self.assertEqual(len({mutation.id for mutation in MUTATIONS}), len(MUTATIONS))
        for mutation in MUTATIONS:
            with self.subTest(mutation=mutation.id):
                source = (ROOT / mutation.path).read_text(encoding="utf-8")
                self.assertEqual(source.count(mutation.before), 1)
                self.assertNotEqual(mutation.before, mutation.after)

    def test_mutation_status_uses_named_test_failure(self):
        cases = [
            ("4 passed", 0, "survived"),
            ("FAILED tests/test_unit.py::test_case - AssertionError", 1, "killed"),
            (" FAIL  src/unit.test.ts > test case", 1, "killed"),
            ("ERROR collecting source", 2, "invalid"),
            ("FAIL  src/unit.test.ts > test case\nError: Test timed out in 5000ms.", 1, "timeout"),
            ("no tests ran", 5, "uncovered"),
        ]
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            for output, code, status in cases:
                with self.subTest(status=status):
                    args = [sys.executable, "-c", f"print({output!r}); raise SystemExit({code})"]
                    result = process(args, folder, folder / "test.log")
                    self.assertEqual(result["result"], status)


if __name__ == "__main__":
    unittest.main()
