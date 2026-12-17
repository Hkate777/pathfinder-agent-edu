"""Migration, cascade deletion and retention primitives."""

from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from store import (
    add_mistake, connect, delete_mistake, init_db, purge_student,
    record_attempt, record_practice,
)


class TestMaintenance(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "m.db")
        self.conn = connect(self.db)
        init_db(self.conn)

    def tearDown(self):
        self.conn.close()

    def _add(self, student="s1"):
        return add_mistake(self.conn, {
            "student_id": student, "question_text": "q", "steps": ["s"],
            "error_type": "conceptual", "knowledge_point_id": "ALG-7.3",
            "confidence": 0.9, "grounded": True, "provider": "test",
        })

    def test_schema_version_and_pragmas(self):
        self.assertEqual(self.conn.execute("PRAGMA user_version").fetchone()[0], 1)
        self.assertEqual(self.conn.execute("PRAGMA journal_mode").fetchone()[0].lower(), "wal")
        self.assertGreaterEqual(self.conn.execute("PRAGMA busy_timeout").fetchone()[0], 1000)

    def test_naive_timestamps_are_normalised(self):
        mid = self._add()
        self.conn.execute("UPDATE mistakes SET created_at='2026-01-02T03:04:05' WHERE id=?", (mid,))
        self.conn.execute("PRAGMA user_version = 0")  # simulate a pre-migration database
        self.conn.commit()
        self.conn.close()
        self.conn = connect(self.db)
        init_db(self.conn)
        stamped = self.conn.execute("SELECT created_at FROM mistakes WHERE id=?", (mid,)).fetchone()[0]
        self.assertIn("+00:00", stamped)

    def test_delete_mistake_cascades_all_dependents(self):
        mid = self._add()
        record_practice(self.conn, mid, "ALG-7.3 #1", 1, "pass")
        record_attempt(self.conn, mid, "ALG-7.3 #1", "x = 6", "pass", 1)
        self.assertTrue(delete_mistake(self.conn, mid))
        for table in ("mistakes", "practice_log", "practice_attempts"):
            self.assertEqual(self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)
        self.assertFalse(delete_mistake(self.conn, mid))

    def test_purge_student_removes_everything(self):
        first, second = self._add("s1"), self._add("s2")
        self.assertEqual(purge_student(self.conn, "s1"), 1)
        self.assertEqual(
            [row[0] for row in self.conn.execute("SELECT id FROM mistakes")], [second]
        )
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM students WHERE id='s1'").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
