import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def new_id():
    return str(uuid4())


class Database:
    def __init__(self, path=None):
        self.path = path
        self.postgres = path is None

    @classmethod
    def from_env(cls):
        return cls(os.getenv("VEYRA_SQLITE_PATH"))

    @contextmanager
    def connect(self, *, write=False):
        if self.postgres:
            import psycopg
            from psycopg.rows import dict_row

            connection = psycopg.connect(
                os.getenv("DATABASE_URL", ""),
                **({} if os.getenv("DATABASE_URL") else {
                    "host": os.getenv("POSTGRES_HOST", "db"),
                    "dbname": os.getenv("POSTGRES_DB", "veyra"),
                    "user": os.getenv("POSTGRES_USER", "veyra"),
                    "password": os.environ["POSTGRES_PASSWORD"],
                }),
                row_factory=dict_row,
                connect_timeout=5,
            )
        else:
            connection = sqlite3.connect(self.path, timeout=15)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
        try:
            if write:
                # One writer at a time across processes, including imports and migrations.
                connection.execute(
                    "SELECT pg_advisory_xact_lock(19260319)" if self.postgres else "BEGIN IMMEDIATE"
                )
            yield Transaction(connection, self.postgres)
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    def migrate(self):
        with self.connect(write=True) as db:
            db.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY)")
            installed = {row["version"] for row in db.all("SELECT version FROM schema_migrations")}
            for file in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
                if file.stem in installed:
                    continue
                for statement in file.read_text().split(";"):
                    if statement.strip():
                        db.execute(statement)
                db.execute("INSERT INTO schema_migrations VALUES (?)", (file.stem,))


class Transaction:
    def __init__(self, connection, postgres):
        self.connection = connection
        self.postgres = postgres

    def execute(self, query, args=()):
        if self.postgres:
            return self.connection.execute(query.replace("%", "%%").replace("?", "%s"), args)
        return self.connection.execute(query, args)

    def one(self, query, args=()):
        row = self.execute(query, args).fetchone()
        return dict(row) if row is not None else None

    def all(self, query, args=()):
        return [dict(row) for row in self.execute(query, args).fetchall()]
