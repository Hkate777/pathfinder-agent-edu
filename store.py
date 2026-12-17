"""SQLite persistence: append-only mistakes, recomputed gap profiles, practice log."""

from __future__ import annotations

import os
import sqlite3
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS students (
    id TEXT PRIMARY KEY,
    grade TEXT,
    class_id TEXT
);
CREATE TABLE IF NOT EXISTS mistakes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    image_path TEXT,
    question_text TEXT,
    steps TEXT,
    broken_step TEXT,
    error_type TEXT,
    knowledge_point_id TEXT,
    confidence REAL,
    grounded INTEGER,
    provider TEXT
);
CREATE TABLE IF NOT EXISTS practice_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mistake_id INTEGER NOT NULL,
    item_id TEXT,
    due_day INTEGER,
    result TEXT,
    logged_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mistake_details (
    mistake_id INTEGER PRIMARY KEY REFERENCES mistakes(id),
    explanation TEXT,
    grounding_score REAL,
    needs_review INTEGER NOT NULL,
    source TEXT
);
CREATE TABLE IF NOT EXISTS teacher_reviews (
    mistake_id INTEGER PRIMARY KEY REFERENCES mistakes(id),
    decision TEXT NOT NULL CHECK(decision IN ('confirmed', 'rejected')),
    note TEXT NOT NULL,
    reviewed_at TEXT NOT NULL
);
-- A teacher may assign the syllabus knowledge point when automatic grounding
-- stayed below threshold. This is the only way an "unmapped" case reaches practice.
CREATE TABLE IF NOT EXISTS teacher_kp_override (
    mistake_id INTEGER PRIMARY KEY REFERENCES mistakes(id),
    knowledge_point_id TEXT NOT NULL,
    decided_at TEXT NOT NULL
);
-- Idempotency: one submission (student + input) maps to exactly one stored
-- mistake, so a browser refresh cannot create a duplicate row.
CREATE TABLE IF NOT EXISTS submissions (
    submission_key TEXT PRIMARY KEY,
    mistake_id INTEGER NOT NULL REFERENCES mistakes(id),
    created_at TEXT NOT NULL
);
-- Verified practice attempts. A later failure is allowed after an earlier pass:
-- mastery is a sequence, not an irreversible self-report.
CREATE TABLE IF NOT EXISTS practice_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mistake_id INTEGER NOT NULL REFERENCES mistakes(id),
    item_id TEXT NOT NULL,
    answer TEXT,
    verdict TEXT NOT NULL CHECK(verdict IN ('pass', 'fail', 'unknown')),
    logged_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS mistakes_student ON mistakes(student_id, id);
CREATE INDEX IF NOT EXISTS practice_by_mistake ON practice_log(mistake_id, item_id, result);
"""


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_timestamp(value: str) -> Optional[datetime]:
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


SCHEMA_VERSION = 1


def connect(db_path: str) -> sqlite3.Connection:
    os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    version = int(conn.execute("PRAGMA user_version").fetchone()[0])
    if version < SCHEMA_VERSION:
        # Legacy rows mixed naive and aware timestamps. Normalise in place once
        # so date maths and the isolation/retention scripts see one format.
        for table, column in (
            ("mistakes", "created_at"),
            ("practice_log", "logged_at"),
            ("practice_attempts", "logged_at"),
            ("teacher_reviews", "reviewed_at"),
            ("teacher_kp_override", "decided_at"),
            ("submissions", "created_at"),
        ):
            try:
                rows = conn.execute(
                    f"SELECT rowid, {column} AS stamped FROM {table} "
                    f"WHERE {column} IS NOT NULL AND {column} NOT LIKE '%+%' "
                    f"AND {column} NOT LIKE '%Z'"
                ).fetchall()
                for row in rows:
                    conn.execute(
                        f"UPDATE {table} SET {column}=? WHERE rowid=?",
                        (f"{row[1]}+00:00", row[0]),
                    )
            except sqlite3.OperationalError:  # table absent in an older database
                continue
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    conn.commit()


def add_mistake(
    conn: sqlite3.Connection, record: Dict[str, Any], *,
    details: Optional[Dict[str, Any]] = None, commit: bool = True,
) -> int:
    cur = conn.execute(
        """INSERT INTO mistakes
           (student_id, created_at, image_path, question_text, steps, broken_step,
            error_type, knowledge_point_id, confidence, grounded, provider)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (
            record.get("student_id", "anon"),
            record.get("created_at") or utc_now().isoformat(timespec="seconds"),
            record.get("image_path"),
            record.get("question_text", ""),
            "\n".join(record.get("steps", []) or []),
            record.get("broken_step"),
            record.get("error_type"),
            record.get("knowledge_point_id"),
            record.get("confidence"),
            1 if record.get("grounded") else 0,
            record.get("provider", ""),
        ),
    )
    mistake_id = int(cur.lastrowid)
    if details is not None:
        conn.execute(
            """INSERT INTO mistake_details (mistake_id, explanation, grounding_score, needs_review, source)
               VALUES (?, ?, ?, ?, ?)""",
            (mistake_id, details.get("explanation"), details.get("grounding_score"),
             int(details["needs_review"]), details.get("source")),
        )
    if commit:
        conn.commit()
    return mistake_id


def find_submission(conn: sqlite3.Connection, submission_key: str) -> Optional[int]:
    """Return the mistake id already stored for this submission, if any."""
    row = conn.execute(
        "SELECT mistake_id FROM submissions WHERE submission_key=?", (submission_key,)
    ).fetchone()
    return int(row["mistake_id"]) if row else None


def record_submission(conn: sqlite3.Connection, submission_key: str, mistake_id: int) -> None:
    conn.execute(
        "INSERT INTO submissions (submission_key, mistake_id, created_at) VALUES (?, ?, ?)",
        (submission_key, mistake_id, utc_now().isoformat(timespec="seconds")),
    )


def save_kp_override(conn: sqlite3.Connection, mistake_id: int, knowledge_point_id: str) -> bool:
    """Bind a teacher-assigned knowledge point to an unmapped mistake."""
    if not knowledge_point_id or not knowledge_point_id.strip():
        raise ValueError("Knowledge point override must be a non-empty id.")
    cur = conn.execute(
        """INSERT INTO teacher_kp_override (mistake_id, knowledge_point_id, decided_at)
           VALUES (?, ?, ?)
           ON CONFLICT(mistake_id) DO UPDATE SET
             knowledge_point_id=excluded.knowledge_point_id, decided_at=excluded.decided_at""",
        (mistake_id, knowledge_point_id.strip(), utc_now().isoformat(timespec="seconds")),
    )
    conn.commit()
    return cur.rowcount == 1


def effective_kp(conn: sqlite3.Connection, mistake_id: int) -> Optional[str]:
    row = conn.execute(
        """SELECT COALESCE(o.knowledge_point_id, m.knowledge_point_id) AS kp
           FROM mistakes m LEFT JOIN teacher_kp_override o ON o.mistake_id=m.id
           WHERE m.id=?""",
        (mistake_id,),
    ).fetchone()
    return row["kp"] if row else None


def record_practice(
    conn: sqlite3.Connection, mistake_id: int, item_id: str, due_day: int, result: str, *,
    max_per_day: Optional[int] = None, not_before: Optional[date] = None,
) -> bool:
    now = utc_now()
    today = now.astimezone().date()
    if not_before and today < not_before:
        return False
    with conn:
        if max_per_day is not None:
            # Reserve the write before checking the limit; browser sessions can submit concurrently.
            conn.execute("BEGIN IMMEDIATE")
            student = conn.execute("SELECT student_id FROM mistakes WHERE id=?", (mistake_id,)).fetchone()
            if student is None:
                return False
            studied = practice_on(conn, student["student_id"], today)
            if len(studied) >= max_per_day and (mistake_id, item_id) not in studied:
                return False
        cur = conn.execute(
            """INSERT INTO practice_log (mistake_id, item_id, due_day, result, logged_at)
               SELECT ?, ?, ?, ?, ?
               WHERE EXISTS (SELECT 1 FROM mistakes WHERE id=?)""",
            (mistake_id, item_id, due_day, result, now.isoformat(timespec="seconds"), mistake_id),
        )
    return cur.rowcount == 1


def record_attempt(
    conn: sqlite3.Connection, mistake_id: int, item_id: str, answer: str, verdict: str,
    due_day: int, *, max_per_day: Optional[int] = None, not_before: Optional[date] = None,
) -> bool:
    """Log a CAS/CAS-assisted answer attempt; verdict is pass/fail/unknown."""
    if verdict not in ("pass", "fail", "unknown"):
        raise ValueError("verdict must be pass, fail or unknown")
    if not record_practice(conn, mistake_id, item_id, due_day,
                           "pass" if verdict == "pass" else "retry",
                           max_per_day=max_per_day, not_before=not_before):
        return False
    conn.execute(
        """INSERT INTO practice_attempts (mistake_id, item_id, answer, verdict, logged_at)
           VALUES (?, ?, ?, ?, ?)""",
        (mistake_id, item_id, answer, verdict, utc_now().isoformat(timespec="seconds")),
    )
    conn.commit()
    return True


def mastery(conn: sqlite3.Connection, student_id: str, knowledge_point: str) -> Optional[Dict[str, Any]]:
    """Mastery estimated from a recency-weighted sequence of verified attempts.

    Unknown CAS verdicts are recorded but excluded from the denominator: an
    unsupported answer is not evidence of non-mastery.
    """
    rows = conn.execute(
        """SELECT a.verdict FROM practice_attempts a
           JOIN mistakes m ON m.id=a.mistake_id
           LEFT JOIN teacher_kp_override o ON o.mistake_id=m.id
           WHERE m.student_id=? AND COALESCE(o.knowledge_point_id, m.knowledge_point_id)=?
           ORDER BY a.id DESC LIMIT 8""",
        (student_id, knowledge_point),
    ).fetchall()
    if not rows:
        return None
    known = [(2 ** (len(rows) - 1 - i), row["verdict"])
             for i, row in enumerate(rows) if row["verdict"] != "unknown"]
    denominator = sum(weight for weight, _ in known)
    correct = sum(weight for weight, verdict in known if verdict == "pass")
    return {
        "attempts": len(rows),
        "correct": sum(1 for _, verdict in known if verdict == "pass"),
        "level": round(correct / denominator, 3) if denominator else 0.0,
        "last": rows[0]["verdict"],
    }


def practice_on(conn: sqlite3.Connection, student_id: str, day: date) -> set[tuple[int, str]]:
    return {
        (row["mistake_id"], row["item_id"]) for row in conn.execute(
            """SELECT DISTINCT p.mistake_id, p.item_id FROM practice_log p
               JOIN mistakes m ON m.id=p.mistake_id WHERE m.student_id=?
               AND date(p.logged_at, 'localtime')=?""",
            (student_id, day.isoformat()),
        )
    }


def completed_practice(conn: sqlite3.Connection, student_id: str) -> Dict[int, set[str]]:
    completed: Dict[int, set[str]] = {}
    for row in conn.execute(
        """SELECT DISTINCT p.mistake_id, p.item_id FROM practice_log p
           JOIN mistakes m ON m.id=p.mistake_id WHERE m.student_id=? AND p.result='pass'""",
        (student_id,),
    ):
        completed.setdefault(row["mistake_id"], set()).add(row["item_id"])
    return completed


def register_student(conn: sqlite3.Connection, student_id: str, class_id: Optional[str] = None) -> None:
    conn.execute(
        """INSERT INTO students (id, class_id) VALUES (?, ?)
           ON CONFLICT(id) DO UPDATE SET class_id=excluded.class_id""",
        (student_id, class_id),
    )
    conn.commit()


def list_classes(conn: sqlite3.Connection) -> List[str]:
    return [row[0] for row in conn.execute(
        "SELECT DISTINCT class_id FROM students WHERE class_id IS NOT NULL ORDER BY class_id"
    )]


def list_students(conn: sqlite3.Connection, class_id: Optional[str] = None) -> List[Dict[str, Any]]:
    if class_id:
        rows = conn.execute(
            "SELECT id, grade, class_id FROM students WHERE class_id=? ORDER BY id", (class_id,)
        ).fetchall()
    else:
        rows = conn.execute("SELECT id, grade, class_id FROM students ORDER BY id").fetchall()
    return [{"id": r["id"], "grade": r["grade"], "class_id": r["class_id"]} for r in rows]


def import_roster(conn: sqlite3.Connection, rows: List[Dict[str, Any]]) -> Dict[str, int]:
    """Upsert a class roster in one transaction.

    Each row: {student_id, class_id?, grade?}. Blank student_ids are ignored.
    Later rows for the same student overwrite earlier ones, so a re-import is
    idempotent and can move a student between classes. Returns counts of
    inserted / updated rows.
    """
    clean: Dict[str, Dict[str, Optional[str]]] = {}
    for row in rows:
        sid = str(row.get("student_id", "")).strip()
        if not sid:
            continue
        class_id = str(row.get("class_id", "") or "").strip() or None
        grade = str(row.get("grade", "") or "").strip() or None
        clean[sid] = {"class_id": class_id, "grade": grade}
    inserted = 0
    updated = 0
    with conn:
        for sid, values in clean.items():
            exists = conn.execute("SELECT 1 FROM students WHERE id=?", (sid,)).fetchone()
            conn.execute(
                """INSERT INTO students (id, grade, class_id) VALUES (?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET grade=excluded.grade, class_id=excluded.class_id""",
                (sid, values["grade"], values["class_id"]),
            )
            if exists:
                updated += 1
            else:
                inserted += 1
    return {"inserted": inserted, "updated": updated, "total": len(clean)}


def parse_roster_csv(text: str) -> List[Dict[str, str]]:
    """Parse CSV lines of 'student_id,class_id[,grade]' with optional header.

    Tolerant of a BOM, blank lines and whitespace. Malformed lines (missing
    student_id) are skipped by import_roster, so this never raises on input.
    """
    import csv
    from io import StringIO

    rows: List[Dict[str, str]] = []
    reader = csv.reader(StringIO(text.lstrip("\ufeff")))
    for cells in reader:
        if not cells or not any(c.strip() for c in cells):
            continue
        cells = [c.strip() for c in cells]
        if cells[0].lower() in ("student_id", "student id", "id", "学生编号"):
            continue  # header
        rows.append({
            "student_id": cells[0],
            "class_id": cells[1] if len(cells) > 1 else "",
            "grade": cells[2] if len(cells) > 2 else "",
        })
    return rows


DETAILS = """
SELECT m.*, s.class_id, d.explanation, d.grounding_score, d.source,
       COALESCE(o.knowledge_point_id, m.knowledge_point_id) AS effective_kp,
       o.knowledge_point_id AS override_kp,
       COALESCE(d.needs_review,
           m.confidence IS NULL OR m.confidence < ?
           OR COALESCE(TRIM(m.broken_step), '')=''
           OR instr(char(10) || COALESCE(m.steps, '') || char(10),
                    char(10) || m.broken_step || char(10))=0
       ) AS needs_review,
       r.decision, r.note AS review_note, r.reviewed_at
FROM mistakes m
LEFT JOIN students s ON s.id=m.student_id
LEFT JOIN mistake_details d ON d.mistake_id=m.id
LEFT JOIN teacher_reviews r ON r.mistake_id=m.id
LEFT JOIN teacher_kp_override o ON o.mistake_id=m.id
"""


def mistake_history(conn: sqlite3.Connection, student_id: str, threshold: float) -> List[sqlite3.Row]:
    return conn.execute(
        f"{DETAILS} WHERE m.student_id=? ORDER BY m.id DESC", (threshold, student_id),
    ).fetchall()


def mistake_details(conn: sqlite3.Connection, mistake_id: int, threshold: float) -> Optional[sqlite3.Row]:
    return conn.execute(f"{DETAILS} WHERE m.id=?", (threshold, mistake_id)).fetchone()


def review_cases(
    conn: sqlite3.Connection, threshold: float, class_id: Optional[str] = None, *, resolved: bool = False,
) -> List[sqlite3.Row]:
    return conn.execute(
        f"""SELECT * FROM ({DETAILS})
            WHERE (? IS NULL OR class_id=?)
              AND (needs_review OR COALESCE(grounded, 0)=0)
              AND (decision IS NOT NULL)=?
            ORDER BY id DESC""",
        (threshold, class_id, class_id, int(resolved)),
    ).fetchall()


def save_review(conn: sqlite3.Connection, mistake_id: int, decision: str, note: str) -> bool:
    if decision not in ("confirmed", "rejected") or not note.strip():
        raise ValueError("Review requires a decision and a note.")
    cur = conn.execute(
        """INSERT INTO teacher_reviews (mistake_id, decision, note, reviewed_at)
           VALUES (?, ?, ?, ?) ON CONFLICT(mistake_id) DO NOTHING""",
        (mistake_id, decision, note.strip(), utc_now().isoformat(timespec="seconds")),
    )
    conn.commit()
    return cur.rowcount == 1


def save_reviews_batch(conn: sqlite3.Connection, items: List[Dict[str, Any]]) -> int:
    """Save many reviews in one transaction; already-reviewed rows are skipped.

    Each item: {mistake_id, decision, note, kp_override?}. Validation happens
    for the whole batch before any write, so one bad item aborts nothing-or-all
    cleanly. Returns the number of rows actually inserted.
    """
    for item in items:
        if item.get("decision") not in ("confirmed", "rejected"):
            raise ValueError("decision must be confirmed or rejected")
        if not str(item.get("note", "")).strip():
            raise ValueError("a teacher note is required for every review")
    now = utc_now().isoformat(timespec="seconds")
    saved = 0
    with conn:
        for item in items:
            mid = int(item["mistake_id"])
            cur = conn.execute(
                """INSERT INTO teacher_reviews (mistake_id, decision, note, reviewed_at)
                   SELECT ?, ?, ?, ? WHERE EXISTS (SELECT 1 FROM mistakes WHERE id=?)
                     AND NOT EXISTS (SELECT 1 FROM teacher_reviews WHERE mistake_id=?)""",
                (mid, item["decision"], str(item["note"]).strip(), now, mid, mid),
            )
            if cur.rowcount == 1:
                saved += 1
                kp = item.get("kp_override")
                if kp:
                    conn.execute(
                        """INSERT INTO teacher_kp_override (mistake_id, knowledge_point_id, decided_at)
                           VALUES (?, ?, ?)
                           ON CONFLICT(mistake_id) DO UPDATE SET
                             knowledge_point_id=excluded.knowledge_point_id,
                             decided_at=excluded.decided_at""",
                        (mid, kp, now),
                    )
    return saved


def undo_review(conn: sqlite3.Connection, mistake_id: int) -> bool:
    """Return a reviewed case to pending, dropping its teacher KP override too."""
    with conn:
        cur = conn.execute("DELETE FROM teacher_reviews WHERE mistake_id=?", (mistake_id,))
        conn.execute("DELETE FROM teacher_kp_override WHERE mistake_id=?", (mistake_id,))
    return cur.rowcount == 1


def list_mistakes(conn: sqlite3.Connection, student_id: Optional[str] = None, limit: int = 100) -> List[sqlite3.Row]:
    if student_id:
        rows = conn.execute(
            "SELECT * FROM mistakes WHERE student_id=? ORDER BY id DESC LIMIT ?", (student_id, limit)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM mistakes ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return rows


def gap_profile(conn: sqlite3.Connection, student_id: str) -> List[Dict[str, Any]]:
    """Recomputed from append-only mistakes; never mutated in place."""
    rows = conn.execute(
        """SELECT COALESCE(o.knowledge_point_id, m.knowledge_point_id) AS knowledge_point_id,
                  m.error_type, m.created_at FROM mistakes m
           LEFT JOIN teacher_reviews r ON r.mistake_id=m.id
           LEFT JOIN teacher_kp_override o ON o.mistake_id=m.id
           WHERE m.student_id=? AND COALESCE(o.knowledge_point_id, m.knowledge_point_id) IS NOT NULL
             AND r.decision IS NOT 'rejected'
           ORDER BY m.id DESC""",
        (student_id,),
    ).fetchall()
    now = utc_now()
    profile: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        kp = row["knowledge_point_id"]
        seen = parse_timestamp(row["created_at"]) or now
        entry = profile.setdefault(
            kp, {"knowledge_point": kp, "repeat_count": 0, "last_seen": seen, "error_type": row["error_type"]}
        )
        entry["repeat_count"] += 1
        if seen > entry["last_seen"]:
            entry["last_seen"] = seen
            entry["error_type"] = row["error_type"]  # latest mistake defines current severity
    for entry in profile.values():
        cleared = conn.execute(
            """SELECT COUNT(DISTINCT p.mistake_id || ':' || p.item_id) c
               FROM practice_log p JOIN mistakes m ON m.id = p.mistake_id
               LEFT JOIN teacher_kp_override o ON o.mistake_id=m.id
               WHERE m.student_id=? AND COALESCE(o.knowledge_point_id, m.knowledge_point_id)=?
                 AND p.result='pass'""",
            (student_id, entry["knowledge_point"]),
        ).fetchone()["c"]
        entry["cleared_count"] = cleared
        verified = mastery(conn, student_id, kp)
        entry["mastery"] = verified["level"] if verified else None
        entry["attempts"] = verified["attempts"] if verified else 0
        entry["days_since"] = max(0, (now - entry["last_seen"]).days)
        entry["last_seen"] = entry["last_seen"].isoformat(timespec="seconds")
    return sorted(profile.values(), key=lambda e: -e["repeat_count"])


def repeat_error_rate(conn: sqlite3.Connection, student_id: Optional[str] = None, window_days: int = 14) -> Dict[str, Any]:
    """Legacy wiring metric: share of knowledge points seen more than once.

    Kept for backward compatibility with the offline eval contract. It is a
    weak construct — a student who only ever errs once per point scores 0 —
    so the UI uses remediation_relapse_rate instead.
    """
    since = (utc_now() - timedelta(days=window_days)).isoformat(timespec="seconds")
    params: List[Any] = [since]
    where = "WHERE julianday(m.created_at) >= julianday(?) AND r.decision IS NOT 'rejected'"
    if student_id:
        where += " AND m.student_id=?"
        params.append(student_id)
    rows = conn.execute(
        f"""SELECT COALESCE(o.knowledge_point_id, m.knowledge_point_id) kp, COUNT(*) c FROM mistakes m
             LEFT JOIN teacher_reviews r ON r.mistake_id=m.id
             LEFT JOIN teacher_kp_override o ON o.mistake_id=m.id
             {where} AND COALESCE(o.knowledge_point_id, m.knowledge_point_id) IS NOT NULL
             GROUP BY COALESCE(o.knowledge_point_id, m.knowledge_point_id)""",
        params,
    ).fetchall()
    total = sum(r["c"] for r in rows)
    repeat_points = sum(1 for r in rows if r["c"] > 1)
    points = len(rows)
    return {
        "window_days": window_days,
        "distinct_knowledge_points": points,
        "repeat_knowledge_points": repeat_points,
        "repeat_error_rate": round(repeat_points / points, 4) if points else 0.0,
        "observations": total,
    }


def remediation_relapse_rate(
    conn: sqlite3.Connection, student_id: Optional[str] = None, window_days: int = 14,
) -> Dict[str, Any]:
    """Relapse after remediation: fails / chances that follow a verified pass.

    Construct: for each knowledge point, take the FIRST verified pass inside
    the window as the remediation moment. Only attempts logged strictly after
    that moment are count as "chances"; a fail among them is a relapse. Points
    that were never passed are excluded — they have no remediation, so they
    cannot relapse. This removes the old metric's perverse incentive where a
    student who barely practised scored 0%.

    Unknown CAS verdicts are excluded from both sides: an unsupported answer
    is not evidence of either mastery or relapse. When no post-remediation
    chances exist, ``opportunities`` is 0 and callers should show "—" rather
    than 0%.
    """
    since = (utc_now() - timedelta(days=window_days)).isoformat(timespec="seconds")
    params: List[Any] = [since]
    where = "WHERE a.logged_at >= ?"
    if student_id:
        where += " AND m.student_id=?"
        params.append(student_id)
    rows = conn.execute(
        f"""SELECT m.student_id sid,
                   COALESCE(o.knowledge_point_id, m.knowledge_point_id) kp,
                   a.verdict verdict, a.logged_at logged_at
            FROM practice_attempts a
            JOIN mistakes m ON m.id=a.mistake_id
            LEFT JOIN teacher_kp_override o ON o.mistake_id=m.id
            {where}
            ORDER BY m.student_id, kp, a.logged_at, a.id""",
        params,
    ).fetchall()

    points: Dict[tuple[str, str], List[str]] = {}
    for row in rows:
        if row["verdict"] == "unknown" or not row["kp"]:
            continue
        points.setdefault((row["sid"], row["kp"]), []).append(row["verdict"])

    opportunities = 0
    relapses = 0
    remediated_points = 0
    for verdicts in points.values():
        first_pass = next((i for i, v in enumerate(verdicts) if v == "pass"), None)
        if first_pass is None:
            continue
        remediated_points += 1
        after = verdicts[first_pass + 1:]
        opportunities += len(after)
        relapses += sum(1 for v in after if v == "fail")
    return {
        "window_days": window_days,
        "remediated_points": remediated_points,
        "opportunities": opportunities,
        "relapses": relapses,
        "relapse_rate": round(relapses / opportunities, 4) if opportunities else 0.0,
    }


def class_heatmap(
    conn: sqlite3.Connection, class_id: Optional[str] = None, *, by_error: bool = False,
) -> List[Dict[str, Any]]:
    kp = "COALESCE(o.knowledge_point_id, m.knowledge_point_id)"
    conditions = [f"{kp} IS NOT NULL", "r.decision IS NOT 'rejected'"]
    params: List[Any] = []
    if class_id:
        conditions.append("s.class_id=?")
        params.append(class_id)
    rows = conn.execute(
        f"""SELECT {kp} kp, m.error_type, COUNT(*) c
            FROM mistakes m LEFT JOIN students s ON s.id = m.student_id
            LEFT JOIN teacher_reviews r ON r.mistake_id=m.id
            LEFT JOIN teacher_kp_override o ON o.mistake_id=m.id
            WHERE {' AND '.join(conditions)}
            GROUP BY {kp}, m.error_type""",
        params,
    ).fetchall()
    counts: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        entry = counts.setdefault(row["kp"], {"knowledge_point": row["kp"], "mistakes": 0, "error_types": {}})
        entry["mistakes"] += row["c"]
        entry["error_types"][row["error_type"]] = row["c"]
    result = sorted(counts.values(), key=lambda entry: (-entry["mistakes"], entry["knowledge_point"]))
    if not by_error:
        for entry in result:
            del entry["error_types"]
    return result


def delete_mistake(conn: sqlite3.Connection, mistake_id: int) -> bool:
    """Remove one mistake and every dependent row; returns False if not found."""
    if conn.execute("SELECT 1 FROM mistakes WHERE id=?", (mistake_id,)).fetchone() is None:
        return False
    with conn:
        for table in ("practice_attempts", "practice_log", "teacher_reviews",
                      "teacher_kp_override", "mistake_details", "submissions"):
            conn.execute(f"DELETE FROM {table} WHERE mistake_id=?", (mistake_id,))
        # submissions has no FK cascade and is keyed by mistake_id in our schema
        conn.execute("DELETE FROM submissions WHERE mistake_id=?", (mistake_id,))
        conn.execute("DELETE FROM mistakes WHERE id=?", (mistake_id,))
    return True


def purge_student(conn: sqlite3.Connection, student_id: str) -> int:
    """Delete a student's entire history; returns the number of removed mistakes."""
    ids = [row[0] for row in conn.execute("SELECT id FROM mistakes WHERE student_id=?", (student_id,))]
    with conn:
        for mistake_id in ids:
            delete_mistake(conn, mistake_id)
        conn.execute("DELETE FROM students WHERE id=?", (student_id,))
    return len(ids)
