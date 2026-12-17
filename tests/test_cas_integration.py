"""CAS cross-check integration: deterministic verdicts enter the diagnosis flow.

The verifier is independent evidence, not a replacement for the LLM. It must:
  * agree with the four teacher-labelled algebra breakpoints;
  * flag a model claim that a CAS-passing step is broken;
  * surface a breakpoint the model missed instead of silently trusting it;
  * never claim `correct` unless every step is decided and passing.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from diagnose import Pipeline  # noqa: E402
from llm import StubProvider  # noqa: E402
from store import connect  # noqa: E402
from vision import from_text  # noqa: E402

ALGEBRA = ("alg_distributive", "alg_fraction_add", "alg_sign_drop", "alg_square_of_sum")


class ContradictingProvider(StubProvider):
    """Model blames the last step even though CAS verifies it as valid."""

    def diagnose(self, question, steps):
        return {
            "broken_step": steps[-1],
            "error_type": "procedural",
            "knowledge_point_hint": "",
            "confidence": 0.9,
            "explanation": "Model claims the last step is wrong.",
        }


class NoBlameProvider(StubProvider):
    """Model reports no breakpoint at all."""

    def diagnose(self, question, steps):
        return {
            "broken_step": None,
            "error_type": "procedural",
            "knowledge_point_hint": "",
            "confidence": 0.9,
            "explanation": "",
        }


class TestCASCrossCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "cas.db")
        os.environ["DB_PATH"] = self.db
        self.addCleanup(lambda: os.environ.pop("DB_PATH", None))

    def _pipe(self, provider=None):
        return Pipeline(force_offline=True, provider=provider)

    def test_teacher_labeled_breakpoints_agree_with_cas(self):
        pipe = self._pipe()
        for sample_id in ALGEBRA:
            sample = json.loads((ROOT / "samples" / f"{sample_id}.json").read_text(encoding="utf-8"))
            fragment = sample["expected"]["broken_step_contains"]
            expected = next(i for i, step in enumerate(sample["steps"]) if fragment in step)
            parsed = from_text(sample["question"], sample["steps"])
            result = pipe.run(parsed, student_id="cas", save=False)
            self.assertEqual(result["flags"]["cas_first_fail"], expected, sample_id)
            self.assertEqual(result["flags"]["cas_verdicts"][expected], "fail", sample_id)

    def test_contradiction_is_flagged_for_teacher_not_trusted(self):
        base = Pipeline(force_offline=True)
        pipe = Pipeline(force_offline=True, provider=ContradictingProvider(base.cfg))
        parsed = from_text("Solve 2(x+3) = 4x - 6", ["2x + 6 = 4x - 6", "x = 6"])
        result = pipe.run(parsed, student_id="cas", save=False)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["broken_step"], "x = 6")
        self.assertTrue(result["flags"]["cas_conflict"])
        self.assertTrue(result["flags"]["needs_teacher_review"])
        self.assertTrue(all(v == "pass" for v in result["flags"]["cas_verdicts"]))

    def test_missed_breakpoint_is_exposed_as_cas_evidence(self):
        base = Pipeline(force_offline=True)
        pipe = Pipeline(force_offline=True, provider=NoBlameProvider(base.cfg))
        parsed = from_text("Find the value of x: 2(x+3) = 4x - 6",
                           ["2x + 3 = 4x - 6", "3 = 2x - 6", "x = 4.5"])
        result = pipe.run(parsed, student_id="cas", save=False)
        self.assertIsNone(result["broken_step"])
        self.assertEqual(result["flags"]["cas_first_fail"], 0)
        self.assertTrue(result["flags"]["needs_teacher_review"])

    def test_correct_work_cannot_be_labelled_correct_without_cas(self):
        pipe = self._pipe()
        result = pipe.run(from_text("Balance H2 + O2 -> H2O", ["H2 + O2 -> H2O"]),
                          student_id="cas", save=False)
        self.assertNotEqual(result["status"], "correct")
        self.assertEqual(result["flags"]["cas_verdicts"], ["unknown"])
