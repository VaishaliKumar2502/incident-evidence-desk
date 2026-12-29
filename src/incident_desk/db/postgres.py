from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import psycopg
from psycopg.rows import dict_row

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
DEFAULT_DB_URL_ENV = "INCIDENT_DESK_DATABASE_URL"


def database_url(env: dict[str, str] | None = None) -> str:
    env = env or os.environ
    url = env.get(DEFAULT_DB_URL_ENV) or env.get("DATABASE_URL")
    if not url:
        raise RuntimeError(
            f"Missing database URL. Set {DEFAULT_DB_URL_ENV} (preferred) or DATABASE_URL."
        )
    return url


def connect(url: str | None = None) -> psycopg.Connection:
    # Supabase's shared transaction pooler does not support session-bound
    # prepared statements. Disabling automatic preparation also works for
    # direct local/admin connections and keeps both paths behaviorally alike.
    return psycopg.connect(
        url or database_url(), row_factory=dict_row,
        prepare_threshold=None, connect_timeout=5,
    )


@contextmanager
def transaction(url: str | None = None) -> Iterator[psycopg.Connection]:
    with connect(url) as conn:
        with conn.transaction():
            yield conn


def _migration_files() -> list[Path]:
    return sorted(MIGRATIONS_DIR.glob("*.sql"))


def apply_migrations(url: str | None = None) -> list[str]:
    applied: list[str] = []
    with transaction(url) as conn:
        # Serialize concurrent migration runners within this database.
        conn.execute("SELECT pg_advisory_xact_lock(913072115)")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
        seen = {row["version"] for row in rows}
        for path in _migration_files():
            version = path.name
            if version in seen:
                continue
            conn.execute(path.read_text())
            conn.execute("INSERT INTO schema_migrations(version) VALUES (%s)", (version,))
            applied.append(version)
    return applied


def migration_status(url: str | None = None) -> dict[str, object]:
    files = [p.name for p in _migration_files()]
    with connect(url) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        rows = conn.execute(
            "SELECT version, applied_at FROM schema_migrations ORDER BY version"
        ).fetchall()
    applied = [r["version"] for r in rows]
    pending = [f for f in files if f not in set(applied)]
    return {"applied": applied, "pending": pending, "migrations": files}
