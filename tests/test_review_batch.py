"""Batch review + undo: atomicity, idempotency, permission-relevant state."""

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
    effective_kp,
    init_db,
    review_cases,
    save_review,
    save_reviews_batch,
    undo_review,
)


class TestBatchReview(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "b.db")
        self.conn = connect(self.db)
        init_db(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _pending(self, n, kp="ALG-1"):
        ids = []
        for i in range(n):
            ids.append(add_mistake(self.conn, {
                "student_id": f"s{i}", "question_text": f"q{i}", "steps": ["a"],
                "error_type": "conceptual", "knowledge_point_id": kp,
                "confidence": 0.3, "grounded": 0, "provider": "test",
            }))
        return ids

    def test_batch_saves_all_in_one_call(self):
        ids = self._pending(5)
        items = [{"mistake_id": mid, "decision": "confirmed", "note": "checked"} for mid in ids]
        self.assertEqual(save_reviews_batch(self.conn, items), 5)
        self.assertEqual(review_cases(self.conn, .6, resolved=True).__len__(), 5)
        self.assertEqual(review_cases(self.conn, .6, resolved=False), [])

    def test_batch_is_idempotent(self):
        ids = self._pending(3)
        items = [{"mistake_id": mid, "decision": "confirmed", "note": "checked"} for mid in ids]
        self.assertEqual(save_reviews_batch(self.conn, items), 3)
        self.assertEqual(save_reviews_batch(self.conn, items), 0)  # no duplicates

    def test_batch_partial_when_some_already_reviewed(self):
        ids = self._pending(3)
        save_review(self.conn, ids[0], "confirmed", "done earlier")
        items = [{"mistake_id": mid, "decision": "rejected", "note": "batch"} for mid in ids]
        self.assertEqual(save_reviews_batch(self.conn, items), 2)

    def test_batch_applies_kp_override(self):
        mid = self._pending(1, kp=None)[0]
        self.assertIsNone(effective_kp(self.conn, mid))
        save_reviews_batch(self.conn, [{
            "mistake_id": mid, "decision": "confirmed", "note": "assign",
            "kp_override": "ALG-7.3",
        }])
        self.assertEqual(effective_kp(self.conn, mid), "ALG-7.3")

    def test_batch_validates_all_before_writing(self):
        ids = self._pending(2)
        items = [
            {"mistake_id": ids[0], "decision": "confirmed", "note": "ok"},
            {"mistake_id": ids[1], "decision": "confirmed", "note": "   "},
        ]
        with self.assertRaises(ValueError):
            save_reviews_batch(self.conn, items)
        # nothing written: first item must not have leaked in
        self.assertEqual(review_cases(self.conn, .6, resolved=True), [])

    def test_batch_rejects_unknown_decision(self):
        mid = self._pending(1)[0]
        with self.assertRaises(ValueError):
            save_reviews_batch(self.conn, [
                {"mistake_id": mid, "decision": "maybe", "note": "x"},
            ])

    def test_undo_returns_case_to_pending_and_drops_override(self):
        mid = self._pending(1, kp=None)[0]
        save_reviews_batch(self.conn, [{
            "mistake_id": mid, "decision": "confirmed", "note": "assign",
            "kp_override": "ALG-7.3",
        }])
        self.assertEqual(effective_kp(self.conn, mid), "ALG-7.3")
        self.assertTrue(undo_review(self.conn, mid))
        self.assertEqual(review_cases(self.conn, .6, resolved=True), [])
        self.assertEqual(len(review_cases(self.conn, .6, resolved=False)), 1)
        self.assertIsNone(effective_kp(self.conn, mid), "undo must also drop the KP override")

    def test_undo_is_idempotent(self):
        mid = self._pending(1)[0]
        self.assertFalse(undo_review(self.conn, mid))  # nothing to undo
        save_review(self.conn, mid, "rejected", "retry")
        self.assertTrue(undo_review(self.conn, mid))
        self.assertFalse(undo_review(self.conn, mid))

    def test_batch_limit_constant(self):
        import app
        self.assertGreaterEqual(app.BATCH_REVIEW_LIMIT, 30)


if __name__ == "__main__":
    unittest.main()
