-- AI Study Buddy — PostgreSQL schema
-- Run this once against your database before starting the app:
--   psql $DATABASE_URL < schema.sql

CREATE TABLE IF NOT EXISTS quiz_attempts (
    id          SERIAL PRIMARY KEY,
    timestamp   TEXT    NOT NULL,
    score       INTEGER NOT NULL,
    total       INTEGER NOT NULL,
    weak_topics TEXT,
    username    TEXT    NOT NULL DEFAULT 'default'
);

CREATE TABLE IF NOT EXISTS activity (
    id          SERIAL PRIMARY KEY,
    timestamp   TEXT    NOT NULL,
    action      TEXT    NOT NULL,
    username    TEXT    NOT NULL DEFAULT 'default'
);

CREATE INDEX IF NOT EXISTS idx_quiz_attempts_username ON quiz_attempts (username);
CREATE INDEX IF NOT EXISTS idx_activity_username      ON activity (username);
