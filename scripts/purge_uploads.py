"""Delete uploaded photos older than a TTL that are no longer referenced.

Usage:
    python scripts/purge_uploads.py --days 14 --apply
Without --apply it only reports what would be removed.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def referenced(db_path: Path) -> set[str]:
    if not db_path.exists():
        return set()
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            "SELECT image_path FROM mistakes WHERE image_path IS NOT NULL"
        ).fetchall()
    return {Path(row[0]).name for row in rows}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    db_path = Path(os.getenv("DB_PATH", str(ROOT / "data" / "pathfinder.db")))
    folder = db_path.parent / "uploads"
    if not folder.exists():
        print(f"[purge] no upload folder: {folder}")
        return 0
    keep = referenced(db_path)
    cutoff = time.time() - args.days * 86400
    removed = 0
    for path in sorted(folder.iterdir()):
        if not path.is_file() or path.name in keep or path.stat().st_mtime > cutoff:
            continue
        if args.apply:
            path.unlink()
        removed += 1
        print(f"[purge] {'deleted' if args.apply else 'would delete'} {path.name}")
    print(f"[purge] total {removed}, TTL {args.days} days")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
