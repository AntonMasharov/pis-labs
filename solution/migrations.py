"""Versioned SQLite migrations for new and existing databases."""

import sqlite3
from pathlib import Path

from domain import Role, now, require, uid


def migrate(db, specialist_phone):
    db.execute("BEGIN IMMEDIATE")
    try:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            initial_schema(db, specialist_phone)
            db.execute("PRAGMA user_version = 1")
        elif version > 1:
            raise RuntimeError("Эта версия приложения не поддерживает более новую БД.")
        db.commit()
    except Exception:
        db.rollback()
        raise


def initial_schema(db, specialist_phone):
    # Execute individual statements to avoid executescript's implicit commit.
    sql = ""
    for line in (
        Path(__file__)
        .with_name("schema.sql")
        .read_text(encoding="utf-8")
        .splitlines(True)
    ):
        sql += line
        if sqlite3.complete_statement(sql):
            db.execute(sql)
            sql = ""
    if sql.strip():
        raise ValueError("Незавершённая команда в schema.sql")
    db.execute(
        "INSERT INTO users VALUES (?,?,?,?) ON CONFLICT(phone) DO NOTHING",
        (uid(), specialist_phone, Role.SPECIALIST, now()),
    )
    role = db.execute(
        "SELECT role FROM users WHERE phone=?", (specialist_phone,)
    ).fetchone()[0]
    require(role == Role.SPECIALIST, "Телефон специалиста занят заявителем.")
