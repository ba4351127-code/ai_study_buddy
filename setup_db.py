"""Run once to create all tables in PostgreSQL."""
import os
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()

engine = create_engine(os.environ["DATABASE_URL"])

DDL = [
    """CREATE TABLE IF NOT EXISTS quiz_attempts (
        id          SERIAL PRIMARY KEY,
        timestamp   TEXT    NOT NULL,
        score       INTEGER NOT NULL,
        total       INTEGER NOT NULL,
        weak_topics TEXT,
        username    TEXT    NOT NULL DEFAULT 'default'
    )""",
    """CREATE TABLE IF NOT EXISTS activity (
        id          SERIAL PRIMARY KEY,
        timestamp   TEXT    NOT NULL,
        action      TEXT    NOT NULL,
        username    TEXT    NOT NULL DEFAULT 'default'
    )""",
    "CREATE INDEX IF NOT EXISTS idx_quiz_attempts_username ON quiz_attempts (username)",
    "CREATE INDEX IF NOT EXISTS idx_activity_username ON activity (username)",
]

with engine.connect() as conn:
    for stmt in DDL:
        conn.execute(text(stmt))
    conn.commit()

    rows = conn.execute(
        text("SELECT table_name FROM information_schema.tables WHERE table_schema='public'")
    ).fetchall()

print("Schema applied successfully!")
print("Tables in database:", [r[0] for r in rows])
