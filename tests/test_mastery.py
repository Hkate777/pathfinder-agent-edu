"""Verified mastery: a sequence of CAS answers, never an irreversible self-rating."""

from __future__ import annotations

import os
import tempfile
import unittest

from schedule import risk
from store import add_mistake, connect, init_db, mastery, record_attempt


class TestVerifiedMastery(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conn = connect(os.path.join(self.tmp.name, "mastery.db"))
        init_db(self.conn)
        self.mistake = add_mistake(self.conn, {
            "student_id": "s1", "question_text": "Solve 2(x+3)=4x-6", "steps": ["2x+3=4x-6"],
            "error_type": "conceptual", "knowledge_point_id": "ALG-7.3", "confidence": 0.9,
            "grounded": True, "provider": "test",
        })

    def tearDown(self):
        self.conn.close()

    def test_attempts_accumulate_and_can_reverse(self):
        item = "ALG-7.3 #1"
        self.assertTrue(record_attempt(self.conn, self.mistake, item, "x = 6", "pass", 1))
        first = mastery(self.conn, "s1", "ALG-7.3")
        self.assertEqual(first["attempts"], 1)
        self.assertEqual(first["level"], 1.0)
        # A later failure after a pass is allowed and changes mastery.
        self.assertTrue(record_attempt(self.conn, self.mistake, item, "x = 9", "fail", 1))
        second = mastery(self.conn, "s1", "ALG-7.3")
        self.assertEqual(second["attempts"], 2)
        self.assertLess(second["level"], 1.0)
        self.assertTrue(record_attempt(self.conn, self.mistake, item, "x = 6", "pass", 1))
        self.assertGreater(mastery(self.conn, "s1", "ALG-7.3")["level"], second["level"])

    def test_unknown_verdict_is_recorded_but_not_penalised(self):
        record_attempt(self.conn, self.mistake, "ALG-7.3 #1", "cannot read", "unknown", 1)
        result = mastery(self.conn, "s1", "ALG-7.3")
        self.assertEqual(result["attempts"], 1)
        self.assertEqual(result["level"], 0.0)
        self.assertEqual(result["last"], "unknown")
        self.assertEqual(
            self.conn.execute("SELECT COUNT(*) FROM practice_attempts WHERE verdict='unknown'").fetchone()[0], 1
        )

    def test_risk_uses_mastery_and_saturates_legacy_clears(self):
        self.assertLess(risk(2, 0, "conceptual", mastery=1.0), risk(2, 0, "conceptual", mastery=0.0))
        self.assertEqual(risk(2, 0, "conceptual", cleared_count=10),
                         risk(2, 0, "conceptual", cleared_count=3))


if __name__ == "__main__":
    unittest.main()
