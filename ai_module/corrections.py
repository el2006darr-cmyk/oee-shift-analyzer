import sqlite3
from os import getenv
from pathlib import Path

DEFAULT_DB_PATH = (
    Path(__file__).resolve().parents[1]
    / "dataset"
    / "supervisor_corrections.db"
)
DB_PATH = Path(getenv("OEE_CORRECTIONS_DB") or DEFAULT_DB_PATH)

CATEGORIES = {
    "breakdown",
    "changeover",
    "waiting_for_materials",
    "other"
}

def get_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    return sqlite3.connect(DB_PATH)

def initialize_database():
    with get_connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS corrections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                shift_id TEXT NOT NULL,
                event_start TEXT NOT NULL,
                original_category TEXT NOT NULL,
                corrected_category TEXT NOT NULL,
                comment TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(shift_id, event_start)
            )
        """)

def save_correction(
    shift_id: str,
    event_start: str,
    original_category: str,
    corrected_category: str,
    comment: str = ""
):
    if corrected_category not in CATEGORIES:
        raise ValueError("Invalid correction category")

    with get_connection() as connection:
        connection.execute("""
            INSERT INTO corrections (
                shift_id,
                event_start,
                original_category,
                corrected_category,
                comment
            )
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(shift_id, event_start)
            DO UPDATE SET
                original_category = excluded.original_category,
                corrected_category = excluded.corrected_category,
                comment = excluded.comment,
                created_at = CURRENT_TIMESTAMP
        """, (
            shift_id,
            event_start,
            original_category,
            corrected_category,
            comment
        ))


def get_corrections(shift_id: str):
    with get_connection() as connection:
        rows = connection.execute("""
            SELECT event_start, original_category,
                   corrected_category, comment
            FROM corrections
            WHERE shift_id = ?
        """, (shift_id,)).fetchall()

    return [
        {
            "event_start": row[0],
            "original_category": row[1],
            "corrected_category": row[2],
            "comment": row[3]
        }
        for row in rows
    ]


initialize_database()
