"""Class roster import: parsing, upsert idempotency, student isolation."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from store import (  # noqa: E402
    connect,
    import_roster,
    init_db,
    list_classes,
    list_students,
    parse_roster_csv,
)


class TestRosterParsing(unittest.TestCase):
    def test_header_and_whitespace_tolerated(self):
        rows = parse_roster_csv(
            "\ufeffstudent_id,class_id,grade\n"
            " S001 , 1A , F1 \n"
            "\n"
            "S002,1B\n"
        )
        self.assertEqual(rows, [
            {"student_id": "S001", "class_id": "1A", "grade": "F1"},
            {"student_id": "S002", "class_id": "1B", "grade": ""},
        ])

    def test_chinese_header_accepted(self):
        rows = parse_roster_csv("学生编号,班级\nS1,1A")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["student_id"], "S1")


class TestRosterImport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conn = connect(os.path.join(self.tmp.name, "r.db"))
        init_db(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_insert_and_idempotent_reimport(self):
        rows = [{"student_id": "S1", "class_id": "1A", "grade": "F1"},
                {"student_id": "S2", "class_id": "1A"}]
        first = import_roster(self.conn, rows)
        self.assertEqual((first["inserted"], first["updated"]), (2, 0))
        again = import_roster(self.conn, rows)
        self.assertEqual((again["inserted"], again["updated"]), (0, 2))

    def test_later_row_moves_student_between_classes(self):
        import_roster(self.conn, [
            {"student_id": "S1", "class_id": "1A"},
            {"student_id": "S1", "class_id": "1B"},
        ])
        found = [s for s in list_students(self.conn) if s["id"] == "S1"]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["class_id"], "1B")
        self.assertEqual(list_classes(self.conn), ["1B"])

    def test_blank_student_id_ignored(self):
        result = import_roster(self.conn, [
            {"student_id": "   ", "class_id": "1A"},
            {"student_id": "S1", "class_id": "1A"},
        ])
        self.assertEqual(result["inserted"], 1)
        self.assertEqual(len(list_students(self.conn)), 1)

    def test_filter_by_class(self):
        import_roster(self.conn, [
            {"student_id": "S1", "class_id": "1A"},
            {"student_id": "S2", "class_id": "1B"},
        ])
        self.assertEqual([s["id"] for s in list_students(self.conn, "1A")], ["S1"])


if __name__ == "__main__":
    unittest.main()
