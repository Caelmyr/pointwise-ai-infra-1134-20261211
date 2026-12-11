"""Durable cabinet control history and immutable output handoffs."""
import sqlite3


DDL = """
CREATE TABLE IF NOT EXISTS tape (
    scene TEXT PRIMARY KEY, body TEXT NOT NULL, digest TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS survey (
    cabinet TEXT NOT NULL, revision INTEGER NOT NULL, body TEXT NOT NULL,
    PRIMARY KEY (cabinet, revision)
);
CREATE TABLE IF NOT EXISTS draft (
    name TEXT PRIMARY KEY, scene TEXT NOT NULL REFERENCES tape(scene), cabinet TEXT NOT NULL,
    revision INTEGER NOT NULL, body TEXT NOT NULL,
    FOREIGN KEY (cabinet, revision) REFERENCES survey(cabinet, revision)
);
CREATE TABLE IF NOT EXISTS mount (
    draft TEXT PRIMARY KEY REFERENCES draft(name), body TEXT NOT NULL
);
"""


def open_store(path):
    db = sqlite3.connect(path, timeout=3, isolation_level=None)
    try:
        db.execute('PRAGMA journal_mode = WAL')
        db.execute('PRAGMA foreign_keys = ON')
        db.executescript(DDL)
        return db
    except BaseException:
        db.close()
        raise
