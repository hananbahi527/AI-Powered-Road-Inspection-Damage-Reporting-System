"""Where the reports live: one local SQLite file, or a remote Postgres database.

``database.py`` owns the schema and the public functions; this package decides
which server answers them, so the rest of the app never learns the difference.

Nothing configured
    The SQLite file beside ``database.py`` (``matab.db``, or ``MATAB_DB_PATH``).
    Reports survive closing and restarting the app on one machine, and are lost
    when a hosted platform replaces the container (Streamlit Community Cloud
    does that every time the app sleeps or is redeployed).

``MATAB_DATABASE_URL`` set
    A Postgres connection string, as an environment variable or as the same key
    in ``.streamlit/secrets.toml`` / the Streamlit Cloud secrets box. Every
    report, defect, status change and photo is written there instead, so the
    data outlives the container and survives weeks of nobody opening the app.

Why a hosted Postgres rather than a hosted SQLite: the free Postgres plans
(Neon, Supabase, Render) all speak the same connection string, so the team can
change provider without touching code. ``docs/STORAGE.md`` compares the options
and gives the setup steps.
"""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Any, Sequence

ENV_VAR = "MATAB_DATABASE_URL"


# --- which server ---------------------------------------------------------
@lru_cache(maxsize=1)
def _secret_url() -> str:
    """The URL from Streamlit secrets, or "" when there is no secrets file.

    A missing secrets file must never break storage, so every lookup failure
    falls back to "not configured".
    """
    try:
        import streamlit as st

        return str(st.secrets.get(ENV_VAR) or "").strip()
    except Exception:
        return ""


def database_url() -> str:
    """The configured Postgres URL, or "" for the local SQLite file."""
    return (os.environ.get(ENV_VAR) or "").strip() or _secret_url()


def reset() -> None:
    """Forget the cached secrets lookup (tests change it between cases)."""
    _secret_url.cache_clear()


def is_remote() -> bool:
    return bool(database_url())


def backend_label() -> str:
    """A short, non-secret description for the page: where reports are kept."""
    url = database_url()
    if not url:
        return "sqlite"
    return "postgres"


def host_of(url: str) -> str:
    """The database host, for a status line. Never returns the password."""
    try:
        tail = url.split("://", 1)[1]
        authority = tail.split("/", 1)[0]
        host = authority.rsplit("@", 1)[-1]
        return host.split(":", 1)[0]
    except Exception:
        return ""


# --- connections ----------------------------------------------------------
class SQLiteConnection:
    """The local file, with the same tiny interface as the Postgres one."""

    dialect = "sqlite"

    def __init__(self, path: str | os.PathLike[str]) -> None:
        import sqlite3
        from pathlib import Path

        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(target)
        self._conn.row_factory = sqlite3.Row

    def execute(self, sql: str, params: Sequence[Any] = ()) -> Any:
        return self._conn.execute(sql, tuple(params))

    def table_columns(self, table: str) -> set[str]:
        rows = self._conn.execute(f"PRAGMA table_info({table})").fetchall()
        return {row["name"] for row in rows}

    def __enter__(self) -> "SQLiteConnection":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        if exc_type is None:
            self._conn.commit()
        else:
            self._conn.rollback()
        return False

    def close(self) -> None:
        self._conn.close()


class PostgresConnection:
    """A remote Postgres database, driven through psycopg 3.

    ``?`` placeholders are translated to psycopg's ``%s`` so the SQL in
    ``database.py`` stays identical for both backends. None of that SQL contains
    a ``%`` or a ``?`` inside a string literal, which is what makes the plain
    substitution safe; keep it that way when adding a query.
    """

    dialect = "postgres"

    def __init__(self, url: str, timeout: int = 15) -> None:
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as exc:  # pragma: no cover - depends on the install
            raise RuntimeError(
                "psycopg is not installed, so a remote database cannot be used. "
                "Install it with: pip install 'psycopg[binary]'"
            ) from exc
        self._conn = psycopg.connect(url, row_factory=dict_row, connect_timeout=timeout)

    @staticmethod
    def translate(sql: str) -> str:
        return sql.replace("?", "%s")

    def execute(self, sql: str, params: Sequence[Any] = ()) -> Any:
        return self._conn.execute(self.translate(sql), tuple(params))

    def table_columns(self, table: str) -> set[str]:
        rows = self._conn.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = %s",
            (table,),
        ).fetchall()
        return {row["column_name"] for row in rows}

    def __enter__(self) -> "PostgresConnection":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        if exc_type is None:
            self._conn.commit()
        else:
            self._conn.rollback()
        return False

    def close(self) -> None:
        self._conn.close()


def connect(
    db_path: str | os.PathLike[str] | None = None,
    *,
    url: str | None = None,
) -> SQLiteConnection | PostgresConnection:
    """Open the configured database.

    An explicit ``db_path`` always means a local SQLite file: that is how the
    tests and the local runs stay isolated from a configured server.
    """
    if db_path is not None:
        return SQLiteConnection(db_path)
    remote = url if url is not None else database_url()
    if remote:
        return PostgresConnection(remote)
    raise RuntimeError("connect() needs a db_path or a configured MATAB_DATABASE_URL")


__all__ = [
    "ENV_VAR",
    "PostgresConnection",
    "SQLiteConnection",
    "backend_label",
    "connect",
    "database_url",
    "host_of",
    "is_remote",
    "reset",
]
