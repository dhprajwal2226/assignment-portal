"""Tiny database layer. SQLite for dev/tests, MySQL (PyMySQL) for Docker/cloud.
Queries are written once with '?' placeholders and translated for MySQL."""
import os
import sqlite3
import time
from urllib.parse import urlparse, unquote

from flask import current_app, g


class DB:
    def __init__(self, conn, kind):
        self.conn, self.kind = conn, kind

    def _sql(self, sql):
        return sql.replace("?", "%s") if self.kind == "mysql" else sql

    def query(self, sql, args=()):
        cur = self.conn.cursor()
        cur.execute(self._sql(sql), args)
        rows = [dict(r) for r in cur.fetchall()]
        cur.close()
        return rows

    def one(self, sql, args=()):
        rows = self.query(sql, args)
        return rows[0] if rows else None

    def execute(self, sql, args=()):
        cur = self.conn.cursor()
        cur.execute(self._sql(sql), args)
        last = cur.lastrowid
        cur.close()
        self.conn.commit()
        return last


def _connect(url):
    if url.startswith("mysql"):
        import pymysql
        u = urlparse(url)
        conn = pymysql.connect(
            host=u.hostname, port=u.port or 3306, user=unquote(u.username or ""),
            password=unquote(u.password or ""), database=u.path.lstrip("/"),
            cursorclass=pymysql.cursors.DictCursor, autocommit=True, connect_timeout=5)
        return DB(conn, "mysql")
    path = url.replace("sqlite:///", "", 1)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return DB(conn, "sqlite")


def get_db():
    if "db" not in g:
        g.db = _connect(current_app.config["DATABASE_URL"])
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.conn.close()


def init_db(retries=30):
    """Create tables if missing. Retries because the DB container may still be starting."""
    schema_dir = os.path.join(os.path.dirname(__file__), "..")
    for attempt in range(retries):
        try:
            db = _connect(current_app.config["DATABASE_URL"])
            break
        except Exception as exc:  # DB not ready yet
            if attempt == retries - 1:
                raise
            current_app.logger.warning("Waiting for database (%s)", exc)
            time.sleep(2)
    with open(os.path.join(schema_dir, f"schema_{db.kind}.sql")) as f:
        for stmt in f.read().split(";"):
            if stmt.strip():
                db.execute(stmt)
    db.conn.close()


def init_app(app):
    app.teardown_appcontext(close_db)
    with app.app_context():
        init_db()
