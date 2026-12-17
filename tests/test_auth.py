"""Minimal PIN/role gate: fail closed, role-scoped pages and student visibility."""

from __future__ import annotations

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import auth
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")
PAGE_ROLES = {"diagnose": "student", "path": "student", "history": "student",
              "class": "teacher", "review": "teacher"}


class TestAuthHelpers(unittest.TestCase):
    def test_pin_verification_fails_closed(self):
        with patch.dict(os.environ, {"STUDENT_PIN": "1234"}, clear=True):
            self.assertTrue(auth.verify_pin("student", " 1234 "))
            self.assertFalse(auth.verify_pin("student", "9999"))
            self.assertFalse(auth.verify_pin("teacher", "1234"))  # no teacher PIN set
            self.assertFalse(auth.verify_pin("admin", "1234"))

    def test_pagescope_and_student_visibility(self):
        self.assertEqual(set(auth.allowed_pages("student", PAGE_ROLES)), {"diagnose", "path", "history"})
        self.assertFalse(auth.can_access("student", "review", PAGE_ROLES))
        self.assertTrue(auth.can_view_student("teacher", "anyone", "student-07"))
        self.assertTrue(auth.can_view_student("student", "student-07", "student-07"))
        self.assertFalse(auth.can_view_student("student", "student-07", "student-08"))


class TestAuthApp(unittest.TestCase):
    def test_auth_gate_hides_teacher_pages_until_login(self):
        with TemporaryDirectory() as folder:
            env = {
                "DB_PATH": str(Path(folder) / "auth.db"),
                "PATHFINDER_OFFLINE": "1",
                "PATHFINDER_AUTH": "1",
                "STUDENT_PIN": "1111",
                "TEACHER_PIN": "2222",
            }
            with patch.dict(os.environ, env):
                app = AppTest.from_file(APP)
                app.run()
                self.assertFalse(app.exception)
                labels = [button.label for button in app.button]
                self.assertIn("进入工作台", labels)
                self.assertNotIn("班级学情", labels)
                self.assertNotIn("复核队列", labels)


if __name__ == "__main__":
    unittest.main()
