"""SQLite persistence layer for receptionist check-ins, search, and settled bills."""

from __future__ import annotations

import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

APP_DIR = Path(__file__).resolve().parents[1]


def get_db_path() -> Path:
    """Resolve database path dynamically so tests can isolate via RECEPTION_DB_PATH."""
    return Path(os.environ.get("RECEPTION_DB_PATH", str(APP_DIR / "reception.db")))


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    db_path = get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        yield conn
        conn.commit()
    finally:
        conn.close()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _row_to_stay(row: sqlite3.Row) -> dict:
    bill_data = json.loads(row["bill_json"]) if row["bill_json"] else None
    return {
        "booking_id": row["booking_id"],
        "property": row["property"],
        "guest": row["guest"],
        "room_type": row["room_type"],
        "check_in": row["check_in"],
        "check_out": row["check_out"],
        "nights": row["nights"],
        "rate_paise": row["rate_paise"],
        "discount_pct": row["discount_pct"],
        "extras_paise": row["extras_paise"],
        "status": row["status"],
        "bill": bill_data,
        "created_at": row["created_at"],
        "checked_out_at": row["checked_out_at"],
    }


def _seed_initial_guests(conn: sqlite3.Connection) -> None:
    """Populate initial active check-ins once on first startup so search/checkout works immediately."""
    seeded = conn.execute("SELECT value FROM meta WHERE key = 'seeded'").fetchone()
    if seeded is not None:
        return

    count = conn.execute("SELECT COUNT(*) FROM stays").fetchone()[0]
    if count == 0:
        today = date.today()
        d_m2 = (today - timedelta(days=2)).isoformat()
        d_m1 = (today - timedelta(days=1)).isoformat()
        d_0 = today.isoformat()
        d_p2 = (today + timedelta(days=2)).isoformat()
        d_p3 = (today + timedelta(days=3)).isoformat()
        now = _now_iso()

        demo_rows = [
            ("B1023", "BLR1", "Aarav Nair", "Deluxe", d_m1, None, None, 450000, 0, 0, "checked_in", None, now, None),
            ("B1024", "BLR1", "Diya Sharma", "Suite", d_m2, None, None, 820000, 0, 0, "checked_in", None, now, None),
            ("B1025", "BLR2", "Kabir Verma", "Standard", d_m1, d_p2, 3, 333333, 7, 35000, "checked_in", None, now, None),
            ("B1026", "MYS1", "Neha Kulkarni", "Suite", d_0, d_p3, 3, 800000, 10, 50000, "checked_in", None, now, None),
        ]
        conn.executemany(
            """
            INSERT OR IGNORE INTO stays (
                booking_id, property, guest, room_type, check_in, check_out,
                nights, rate_paise, discount_pct, extras_paise, status,
                bill_json, created_at, checked_out_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            demo_rows,
        )

    conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('seeded', '1')")


def _ensure_nullable_checkout_columns(conn: sqlite3.Connection) -> None:
    """Migrate older stays tables where check_out/nights had NOT NULL constraints."""
    cols = conn.execute("PRAGMA table_info(stays)").fetchall()
    needs_migration = any(c["name"] in {"check_out", "nights"} and c["notnull"] == 1 for c in cols)
    if not needs_migration:
        return

    conn.execute("ALTER TABLE stays RENAME TO stays_legacy")
    conn.execute(
        """
        CREATE TABLE stays (
            booking_id TEXT PRIMARY KEY,
            property TEXT NOT NULL,
            guest TEXT NOT NULL,
            room_type TEXT NOT NULL,
            check_in TEXT NOT NULL,
            check_out TEXT,
            nights INTEGER,
            rate_paise INTEGER NOT NULL,
            discount_pct INTEGER NOT NULL,
            extras_paise INTEGER NOT NULL,
            status TEXT NOT NULL,
            bill_json TEXT,
            created_at TEXT NOT NULL,
            checked_out_at TEXT
        )
        """
    )
    conn.execute("INSERT INTO stays SELECT * FROM stays_legacy")
    conn.execute("DROP TABLE stays_legacy")


def init_db(seed: bool = True) -> None:
    """Create database tables if absent and optionally seed sample check-ins."""
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS stays (
                booking_id TEXT PRIMARY KEY,
                property TEXT NOT NULL,
                guest TEXT NOT NULL,
                room_type TEXT NOT NULL,
                check_in TEXT NOT NULL,
                check_out TEXT,
                nights INTEGER,
                rate_paise INTEGER NOT NULL,
                discount_pct INTEGER NOT NULL,
                extras_paise INTEGER NOT NULL,
                status TEXT NOT NULL,
                bill_json TEXT,
                created_at TEXT NOT NULL,
                checked_out_at TEXT
            )
            """
        )
        _ensure_nullable_checkout_columns(conn)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        if seed:
            _seed_initial_guests(conn)


def _compute_next_booking_id(conn: sqlite3.Connection) -> str:
    rows = conn.execute("SELECT booking_id FROM stays").fetchall()
    max_num = 1022
    for r in rows:
        match = re.fullmatch(r"B(\d+)", r["booking_id"])
        if match:
            max_num = max(max_num, int(match.group(1)))
    return f"B{max_num + 1}"


def list_stays(q: str = "", status: str = "all", prop: str = "all") -> dict:
    """Return filtered stays plus front-desk summary counts."""
    query = q.strip().lower()
    prop_norm = prop.strip().upper()

    with get_connection() as conn:
        all_rows = conn.execute(
            """
            SELECT * FROM stays
            ORDER BY CASE WHEN status = 'checked_in' THEN 0 ELSE 1 END,
                     created_at DESC,
                     booking_id DESC
            """
        ).fetchall()

        checked_in_count = 0
        checked_out_count = 0
        total_billed_paise = 0
        properties_set: set[str] = set()
        filtered: list[dict] = []

        for r in all_rows:
            stay = _row_to_stay(r)
            if stay["property"]:
                properties_set.add(stay["property"])
            if stay["status"] == "checked_in":
                checked_in_count += 1
            else:
                checked_out_count += 1
                if stay["bill"]:
                    total_billed_paise += stay["bill"]["total_paise"]

            if status != "all" and stay["status"] != status:
                continue
            if prop_norm and prop_norm != "ALL" and stay["property"] != prop_norm:
                continue
            if query:
                haystack_name = stay["guest"].lower()
                haystack_id = stay["booking_id"].lower()
                if query not in haystack_name and query not in haystack_id:
                    continue
            filtered.append(stay)

        next_id = _compute_next_booking_id(conn)

    return {
        "stays": filtered,
        "summary": {
            "checked_in_count": checked_in_count,
            "checked_out_count": checked_out_count,
            "total_billed_paise": total_billed_paise,
            "properties": sorted(properties_set),
            "next_booking_id": next_id,
        },
    }


def get_stay(booking_id: str) -> dict | None:
    bid = booking_id.strip()
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM stays WHERE booking_id = ?", (bid,)).fetchone()
    return _row_to_stay(row) if row else None


def booking_exists(booking_id: str) -> bool:
    bid = booking_id.strip()
    with get_connection() as conn:
        row = conn.execute("SELECT 1 FROM stays WHERE booking_id = ?", (bid,)).fetchone()
    return row is not None


def create_checkin(cleaned: dict, room_type: str) -> dict:
    now = _now_iso()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO stays (
                booking_id, property, guest, room_type, check_in, check_out,
                nights, rate_paise, discount_pct, extras_paise, status,
                bill_json, created_at, checked_out_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'checked_in', NULL, ?, NULL)
            """,
            (
                cleaned["booking_id"],
                cleaned["property"],
                cleaned["guest"],
                room_type.strip() or "Standard",
                cleaned["check_in"],
                cleaned["check_out"],
                cleaned["nights"],
                cleaned["rate_paise"],
                cleaned["discount_pct"],
                cleaned["extras_paise"],
                now,
            ),
        )
    stay = get_stay(cleaned["booking_id"])
    assert stay is not None
    return stay


def complete_checkout(booking_id: str, cleaned: dict, bill_dict: dict) -> dict:
    now = _now_iso()
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE stays
               SET check_out = ?,
                   nights = ?,
                   discount_pct = ?,
                   extras_paise = ?,
                   status = 'checked_out',
                   bill_json = ?,
                   checked_out_at = ?
             WHERE booking_id = ?
            """,
            (
                cleaned["check_out"],
                cleaned["nights"],
                cleaned["discount_pct"],
                cleaned["extras_paise"],
                json.dumps(bill_dict),
                now,
                booking_id.strip(),
            ),
        )
    stay = get_stay(booking_id)
    assert stay is not None
    return stay
