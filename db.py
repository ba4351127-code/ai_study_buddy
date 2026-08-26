import json
import os
from collections import Counter
from datetime import date, datetime, timedelta

import streamlit as st
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine


def _get_database_url() -> str:
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        raise RuntimeError(
            "DATABASE_URL environment variable is not set.\n"
            "Copy .env.example to .env and fill in your PostgreSQL connection string."
        )
    return url


@st.cache_resource
def get_connection() -> Engine:
    """Return a cached SQLAlchemy engine and ensure the schema exists."""
    engine = create_engine(_get_database_url(), pool_pre_ping=True)
    with engine.connect() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS quiz_attempts (
                id          SERIAL PRIMARY KEY,
                timestamp   TEXT    NOT NULL,
                score       INTEGER NOT NULL,
                total       INTEGER NOT NULL,
                weak_topics TEXT,
                username    TEXT    NOT NULL DEFAULT 'default'
            )
        """))
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS activity (
                id          SERIAL PRIMARY KEY,
                timestamp   TEXT    NOT NULL,
                action      TEXT    NOT NULL,
                username    TEXT    NOT NULL DEFAULT 'default'
            )
        """))
        conn.execute(text(
            "CREATE INDEX IF NOT EXISTS idx_quiz_attempts_username ON quiz_attempts (username)"
        ))
        conn.execute(text(
            "CREATE INDEX IF NOT EXISTS idx_activity_username ON activity (username)"
        ))
        conn.commit()
    return engine


def log_activity(engine: Engine, username: str, action: str) -> None:
    with engine.connect() as conn:
        conn.execute(
            text(
                "INSERT INTO activity (timestamp, action, username) VALUES (:ts, :action, :username)"
            ),
            {"ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "action": action, "username": username},
        )
        conn.commit()


def log_quiz_attempt(
    engine: Engine, username: str, score: int, total: int, weak_topics: list
) -> None:
    with engine.connect() as conn:
        conn.execute(
            text(
                "INSERT INTO quiz_attempts (timestamp, score, total, weak_topics, username) "
                "VALUES (:ts, :score, :total, :weak, :username)"
            ),
            {
                "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "score": score,
                "total": total,
                "weak": json.dumps(weak_topics),
                "username": username,
            },
        )
        conn.commit()
    log_activity(engine, username, "quiz")


def get_recent_weak_topics(
    engine: Engine, username: str, attempts: int = 5, limit: int = 5
) -> list[str]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT weak_topics FROM quiz_attempts WHERE username = :u "
                "ORDER BY id DESC LIMIT :n"
            ),
            {"u": username, "n": attempts},
        ).fetchall()
    counter: Counter = Counter()
    for (raw,) in rows:
        if raw:
            counter.update(json.loads(raw))
    return [topic for topic, _ in counter.most_common(limit)]


def get_last_score_percentage(engine: Engine, username: str) -> int | None:
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT score, total FROM quiz_attempts WHERE username = :u "
                "ORDER BY id DESC LIMIT 1"
            ),
            {"u": username},
        ).fetchone()
    if not row or not row[1]:
        return None
    return round(row[0] / row[1] * 100)


def get_score_history(engine: Engine, username: str) -> list:
    with engine.connect() as conn:
        return conn.execute(
            text(
                "SELECT timestamp, score, total FROM quiz_attempts WHERE username = :u ORDER BY id"
            ),
            {"u": username},
        ).fetchall()


def get_quiz_stats(engine: Engine, username: str) -> tuple[int, int | None]:
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT COUNT(*), AVG(score * 100.0 / total) FROM quiz_attempts WHERE username = :u"
            ),
            {"u": username},
        ).fetchone()
    count, avg = row
    return count or 0, (round(avg) if avg is not None else None)


def get_streak(engine: Engine, username: str) -> int:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT DISTINCT DATE(timestamp) AS d FROM activity WHERE username = :u"
            ),
            {"u": username},
        ).fetchall()
    dates = {datetime.strptime(row[0], "%Y-%m-%d").date() for row in rows}
    if not dates:
        return 0

    cursor_date = date.today()
    if cursor_date not in dates:
        cursor_date -= timedelta(days=1)
        if cursor_date not in dates:
            return 0

    streak = 0
    while cursor_date in dates:
        streak += 1
        cursor_date -= timedelta(days=1)
    return streak


def get_active_days(engine: Engine, username: str) -> list[str]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT DISTINCT DATE(timestamp) AS d FROM activity WHERE username = :u ORDER BY d DESC"
            ),
            {"u": username},
        ).fetchall()
    return [row[0] for row in rows]
