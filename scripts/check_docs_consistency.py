"""Docs hygiene gate: no competition-era claims, no stale test counts.

Run in CI together with the data isolation gate.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = (ROOT / "README.md", ROOT / "HANDOVER.md")
FORBIDDEN = ("Cyberport", "参赛", "提交邮箱", "Cohen", "赛道", "44 项测试", "44/44")


def main() -> int:
    problems = []
    for doc in DOCS:
        text = doc.read_text(encoding="utf-8")
        for token in FORBIDDEN:
            if token in text:
                problems.append(f"{doc.name}: stale/competition token {token!r}")
    required = ("verifier", "held_out", "unittest")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for token in required:
        if token not in readme:
            problems.append(f"README.md: missing current concept {token!r}")
    held = ROOT / "evaluation" / "held_out.json"
    digest_file = ROOT / "evaluation" / "held_out.hash"
    if not held.exists() or not digest_file.exists():
        problems.append("held_out.json / held_out.hash missing")
    else:
        digest = hashlib.sha256(held.read_bytes()).hexdigest()
        if digest != digest_file.read_text(encoding="utf-8").strip():
            problems.append("held_out hash does not match the frozen file")
    if problems:
        print("[docs] FAIL:")
        for item in problems:
            print(f"  - {item}")
        return 1
    print("[docs] PASS: no stale competition claims; hold-out fingerprint matches")
    return 0


if __name__ == "__main__":
    sys.exit(main())
