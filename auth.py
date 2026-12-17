"""Minimal local authentication for a shared machine.

This is deliberately NOT SSO: it is a PIN gate with two roles, enough to stop
the IDOR/role-mixing problems that make a shared classroom device unsafe.
Set PATHFINDER_AUTH=1 and STUDENT_PIN / TEACHER_PIN in .env to enable it.
When disabled (default), the app keeps its single-user demo behaviour.
"""

from __future__ import annotations

import hmac
import os
from typing import Dict, Iterable, Optional

ROLES = ("student", "teacher")
ROLE_LABELS = {"student": "学生", "teacher": "教师"}


def enabled() -> bool:
    return os.getenv("PATHFINDER_AUTH", "0").strip().lower() in ("1", "true", "yes")


def pin_for(role: str) -> Optional[str]:
    name = "STUDENT_PIN" if role == "student" else "TEACHER_PIN" if role == "teacher" else ""
    return os.getenv(name) or None


def verify_pin(role: str, supplied: str) -> bool:
    """Fail closed: an enabled gate with no configured PIN accepts nobody."""
    if role not in ROLES:
        return False
    expected = pin_for(role)
    if not expected or not isinstance(supplied, str):
        return False
    return hmac.compare_digest(expected, supplied.strip())


def allowed_pages(role: str, page_roles: Dict[str, str]) -> Iterable[str]:
    return [page for page, owner in page_roles.items() if owner == role]


def can_access(role: str, page: str, page_roles: Dict[str, str]) -> bool:
    return page_roles.get(page) == role


def can_view_student(role: str, viewer_id: str, target_id: str) -> bool:
    if role == "teacher":
        return True
    return role == "student" and viewer_id == target_id
