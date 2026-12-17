"""Generate the author-authored held-out evaluation set (not student data).

The cases are synthetic but *independent* of the dev rules, demo samples and
KB practice items: every question carries a unique `留出集 L###` prefix so the
isolation gate can prove dev ∩ held_out = ∅. They are deliberately labelled
"author-authored, not teacher-validated" — this is a generalisation signal,
not an efficacy claim. Run once, then freeze with check_data_isolation --freeze.
"""

from __future__ import annotations

import json
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "evaluation" / "held_out.json"


def linear_correct(index: int, a: int, x0: int, b: int) -> dict:
    c = a * x0 + b
    return {
        "id": f"ho_lin_ok_{index:03d}",
        "question": f"留出集 L{index:03d} 解方程 {a}x + {b} = {c}",
        "steps": [f"{a}x = {c} - {b}", f"x = {x0}"],
        "expected": {"kind": "correct"},
    }


def distributive_error(index: int, a: int, b: int, x0: int) -> dict:
    c = a * (x0 + b)
    wrong = f"{a}x + {b} = {c}"
    return {
        "id": f"ho_dist_err_{index:03d}",
        "question": f"留出集 L{index:03d} 展开并解 {a}(x + {b}) = {c}",
        "steps": [wrong, f"{a}x = {c} - {a * b}", f"x = {x0}"],
        "expected": {
            "kind": "error",
            "error_type": "conceptual",
            "knowledge_point": "ALG-7.3",
            "broken_step_contains": wrong,
        },
    }


def fraction_correct(index: int, d1: int, d2: int) -> dict:
    value = Fraction(1, d1) + Fraction(1, d2)
    rendered = str(value) if value.denominator != 1 else str(value.numerator)
    return {
        "id": f"ho_frac_ok_{index:03d}",
        "question": f"留出集 L{index:03d} 计算 1/{d1} 加 1/{d2}",
        "steps": [f"1/{d1} + 1/{d2} = {rendered}"],
        "expected": {"kind": "correct"},
    }


def late_break(index: int, a: int, b: int, c: int) -> dict:
    x0 = (c + b) // a
    wrong = x0 + 1
    return {
        "id": f"ho_late_err_{index:03d}",
        "question": f"留出集 L{index:03d} 解方程 {a}x - {b} = {c}",
        "steps": [f"{a}x = {c} + {b}", f"x = {wrong}"],
        "expected": {
            "kind": "error",
            "error_type": "careless",
            "knowledge_point": "ALG-7.2",
            "broken_step_contains": f"x = {wrong}",
        },
    }


def build() -> dict:
    cases = []
    for i in range(20):
        a, x0, b = i % 7 + 2, i % 5 + 1, i % 4 + 1
        cases.append(linear_correct(i + 1, a, x0, b))
    for i in range(20):
        a, b, x0 = i % 6 + 2, i % 5 + 2, i % 4 + 1
        cases.append(distributive_error(i + 21, a, b, x0))
    for i in range(10):
        cases.append(fraction_correct(i + 41, i % 6 + 2, i % 7 + 3))
    for i in range(10):
        a, b, c = i % 5 + 2, i % 6 + 2, (i % 5 + 1) * 2
        cases.append(late_break(i + 51, a, b, c))
    return {
        "meta": {
            "name": "author-authored held-out set",
            "version": "1.0",
            "created": "2026-11-19",
            "provenance": "由项目作者编写的综合题，非真实学生资料，未经教师独立标注；"
                          "仅用于测量相对开发集的泛化信号，不构成学习成效或产品结论。",
            "requirements": {"min_cases": 50, "actual": len(cases)},
            "coverage": ["correct work", "first-step conceptual errors", "late-step arithmetic slips",
                         "linear equations", "distributive expansion", "fraction arithmetic"],
        },
        "cases": cases,
    }


if __name__ == "__main__":
    OUT.write_text(json.dumps(build(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} ({len(build()['cases'])} cases)")
