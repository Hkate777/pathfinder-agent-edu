"""Evaluation contract: frozen hold-out, isolation gate and reproducible metadata."""

from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout

import eval as eval_module
from scripts.check_data_isolation import run_gate


class TestEvaluationContract(unittest.TestCase):
    def test_held_out_is_frozen_and_isolated(self):
        self.assertEqual(run_gate(), 0)

    def test_held_out_suite_size_and_shape(self):
        cases = eval_module.suite_samples("held_out")
        self.assertEqual(len(cases), 60)
        self.assertTrue(all("id" in c and "question" in c and "expected" in c for c in cases))

    def test_report_carries_provider_hash_and_hint_policy(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(eval_module.main(["--set", "held_out", "--no-hint"]), 0)
        text = out.getvalue()
        self.assertIn("Provider = offline-rule-baseline", text)
        self.assertIn("Hint = off (ablated)", text)
        self.assertIn("Data hash = ", text)
        self.assertIn("Cases = 60", text)


if __name__ == "__main__":
    unittest.main()
