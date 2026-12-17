"""Relapse-after-remediation metric: construct validity, no API calls."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from store import (  # noqa: E402
    add_mistake,
    connect,
    init_db,
    record_attempt,
    remediation_relapse_rate,
    save_kp_override,
)


class TestRelapse(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "r.db")
        with connect(self.db) as conn:
            init_db(conn)

    def tearDown(self):
        self.tmp.cleanup()

    def _mistake(self, conn, kp, student="s1"):
        return add_mistake(conn, {
            "student_id": student, "question_text": "q", "steps": ["a"],
            "error_type": "procedural", "knowledge_point_id": kp,
            "confidence": 0.9, "grounded": True, "provider": "test",
        })

    def test_no_attempts_gives_no_opportunities(self):
        with connect(self.db) as conn:
            stats = remediation_relapse_rate(conn, "s1")
        self.assertEqual(stats["opportunities"], 0)
        self.assertEqual(stats["relapses"], 0)
        self.assertEqual(stats["relapse_rate"], 0.0)

    def test_never_passed_point_is_excluded(self):
        """All-fail before any pass: no remediation -> not counted."""
        with connect(self.db) as conn:
            mid = self._mistake(conn, "ALG-1")
            record_attempt(conn, mid, "item", "x=1", "fail", 1)
            record_attempt(conn, mid, "item2", "x=2", "fail", 2)
            stats = remediation_relapse_rate(conn, "s1")
        self.assertEqual(stats["remediated_points"], 0)
        self.assertEqual(stats["opportunities"], 0)

    def test_pass_then_fail_counts_as_relapse(self):
        with connect(self.db) as conn:
            mid = self._mistake(conn, "ALG-1")
            record_attempt(conn, mid, "a", "x=1", "pass", 1)
            record_attempt(conn, mid, "b", "x=2", "fail", 2)
            record_attempt(conn, mid, "c", "x=3", "pass", 3)
            stats = remediation_relapse_rate(conn, "s1")
        # first pass = attempt a; after it: fail(b), pass(c) -> 1 relapse / 2 chances
        self.assertEqual(stats["remediated_points"], 1)
        self.assertEqual(stats["opportunities"], 2)
        self.assertEqual(stats["relapses"], 1)
        self.assertAlmostEqual(stats["relapse_rate"], 0.5)

    def test_pass_and_all_correct_gives_zero(self):
        with connect(self.db) as conn:
            mid = self._mistake(conn, "ALG-2")
            record_attempt(conn, mid, "a", "x=1", "pass", 1)
            record_attempt(conn, mid, "b", "x=2", "pass", 2)
            stats = remediation_relapse_rate(conn, "s1")
        self.assertEqual(stats["opportunities"], 1)
        self.assertEqual(stats["relapses"], 0)
        self.assertEqual(stats["relapse_rate"], 0.0)

    def test_unknown_verdicts_excluded_from_both_sides(self):
        with connect(self.db) as conn:
            mid = self._mistake(conn, "ALG-3")
            record_attempt(conn, mid, "a", "?", "unknown", 1)
            record_attempt(conn, mid, "b", "x=1", "pass", 2)
            record_attempt(conn, mid, "c", "?", "unknown", 3)
            record_attempt(conn, mid, "d", "x=2", "fail", 4)
            stats = remediation_relapse_rate(conn, "s1")
        # first known pass = b; after (excluding unknown): fail(d) -> 1/1
        self.assertEqual(stats["opportunities"], 1)
        self.assertEqual(stats["relapses"], 1)
        self.assertAlmostEqual(stats["relapse_rate"], 1.0)

    def test_teacher_kp_override_groups_attempts(self):
        with connect(self.db) as conn:
            mid = self._mistake(conn, None)
            save_kp_override(conn, mid, "ALG-9")
            record_attempt(conn, mid, "a", "x=1", "pass", 1)
            record_attempt(conn, mid, "b", "x=2", "fail", 2)
            stats = remediation_relapse_rate(conn, "s1")
        self.assertEqual(stats["remediated_points"], 1)
        self.assertEqual(stats["relapses"], 1)

    def test_scoped_to_student(self):
        with connect(self.db) as conn:
            m1 = self._mistake(conn, "ALG-1", "s1")
            m2 = self._mistake(conn, "ALG-1", "s2")
            record_attempt(conn, m1, "a", "x=1", "pass", 1)
            record_attempt(conn, m1, "b", "x=2", "fail", 2)
            record_attempt(conn, m2, "a", "x=1", "pass", 1)
            s1 = remediation_relapse_rate(conn, "s1")
            s2 = remediation_relapse_rate(conn, "s2")
        self.assertEqual(s1["relapses"], 1)
        self.assertEqual(s2["opportunities"], 0)


if __name__ == "__main__":
    unittest.main()
