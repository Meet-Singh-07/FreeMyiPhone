"""SQLite SHA-256 verification ledger (vault.db) stored directly on the Pen Drive / Archive."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType
from typing import Any

from locallens.models import MediaCategory

VAULT_SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    source_label TEXT NOT NULL,
    filter_mode TEXT NOT NULL,
    total_files INTEGER NOT NULL,
    verified_files INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS verified_files (
    item_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    source_name TEXT NOT NULL,
    category TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    rel_dest_path TEXT NOT NULL,
    status TEXT NOT NULL,
    verified_at TEXT NOT NULL,
    cleaned_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_verified_sha256 ON verified_files(sha256);
CREATE INDEX IF NOT EXISTS idx_verified_status ON verified_files(status);
"""


def vault_db_path(archive_root: Path) -> Path:
    """Return the path to ``vault.db`` inside ``<ArchiveRoot>/.locallens/vault.db``."""
    return archive_root / ".locallens" / "vault.db"


def _utc_now() -> str:
    return datetime.now(tz=UTC).isoformat()


class VaultDB:
    """Persistent verification & resume ledger living alongside the archived media."""

    def __init__(self, archive_root: Path) -> None:
        self.archive_root = archive_root.expanduser().resolve()
        self.db_file = vault_db_path(self.archive_root)
        self.db_file.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_file)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(VAULT_SCHEMA)
        self._conn.commit()

    def __enter__(self) -> VaultDB:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        """Close the SQLite connection."""
        self._conn.close()

    def start_session(
        self,
        *,
        session_id: str,
        source_label: str,
        filter_mode: str,
        total_files: int,
    ) -> None:
        """Record a new offload session."""
        self._conn.execute(
            """
            INSERT INTO sessions (
                session_id, started_at, source_label, filter_mode, total_files, status
            ) VALUES (?, ?, ?, ?, ?, 'running')
            """,
            (session_id, _utc_now(), source_label, filter_mode, total_files),
        )
        self._conn.commit()

    def finish_session(self, session_id: str, verified_files: int, status: str) -> None:
        """Mark an offload session finished."""
        self._conn.execute(
            """
            UPDATE sessions
            SET finished_at = ?, verified_files = ?, status = ?
            WHERE session_id = ?
            """,
            (_utc_now(), verified_files, status, session_id),
        )
        self._conn.commit()

    def is_already_verified_on_disk(self, item_id: str, expected_size: int) -> bool:
        """Return True only if ``item_id`` is recorded AND physically intact on disk."""
        row = self._conn.execute(
            "SELECT rel_dest_path, size_bytes FROM verified_files WHERE item_id = ?",
            (item_id,),
        ).fetchone()
        if row is None:
            return False
        dest_file = self.archive_root / str(row["rel_dest_path"])
        return (
            dest_file.exists()
            and int(row["size_bytes"]) == expected_size
            and dest_file.stat().st_size == expected_size
        )

    def find_existing_by_sha256(self, sha256: str) -> str | None:
        """Return existing relative path if an identical SHA-256 file is already on disk."""
        row = self._conn.execute(
            "SELECT rel_dest_path, size_bytes FROM verified_files WHERE sha256 = ? LIMIT 1",
            (sha256,),
        ).fetchone()
        if row is None:
            return None
        rel_path = str(row["rel_dest_path"])
        dest_file = self.archive_root / rel_path
        if dest_file.exists() and dest_file.stat().st_size == int(row["size_bytes"]):
            return rel_path
        return None

    def record_verified_file(
        self,
        *,
        item_id: str,
        session_id: str,
        source_name: str,
        category: MediaCategory,
        captured_at: str,
        size_bytes: int,
        sha256: str,
        rel_dest_path: str,
    ) -> None:
        """Persist a SHA-256 verified file into the ledger."""
        self._conn.execute(
            """
            INSERT INTO verified_files (
                item_id, session_id, source_name, category, captured_at,
                size_bytes, sha256, rel_dest_path, status, verified_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'verified', ?)
            ON CONFLICT(item_id) DO UPDATE SET
                session_id = excluded.session_id,
                size_bytes = excluded.size_bytes,
                sha256 = excluded.sha256,
                rel_dest_path = excluded.rel_dest_path,
                status = 'verified',
                verified_at = excluded.verified_at
            """,
            (
                item_id,
                session_id,
                source_name,
                category.value,
                captured_at,
                size_bytes,
                sha256,
                rel_dest_path,
                _utc_now(),
            ),
        )
        self._conn.commit()

    def get_verified_cleanup_candidates(self) -> list[dict[str, Any]]:
        """Return strictly verified items that are STILL physically intact on this drive."""
        rows = self._conn.execute(
            "SELECT * FROM verified_files WHERE status = 'verified' ORDER BY captured_at ASC"
        ).fetchall()
        eligible: list[dict[str, Any]] = []
        for row in rows:
            dest_file = self.archive_root / str(row["rel_dest_path"])
            if dest_file.exists() and dest_file.stat().st_size == int(row["size_bytes"]):
                eligible.append(dict(row))
        return eligible

    def mark_cleaned_from_source(self, item_ids: list[str]) -> None:
        """Mark verified items as moved to iPhone Recently Deleted."""
        now = _utc_now()
        self._conn.executemany(
            "UPDATE verified_files SET status = 'cleaned_from_source', cleaned_at = ? "
            "WHERE item_id = ?",
            [(now, item_id) for item_id in item_ids],
        )
        self._conn.commit()

    def update_verified_rel_path(
        self, item_id: str, new_category: MediaCategory, new_rel: str
    ) -> None:
        """Update category and relative path after an in-place archive re-sort."""
        self._conn.execute(
            "UPDATE verified_files SET category = ?, rel_dest_path = ? WHERE item_id = ?",
            (new_category.value, new_rel, item_id),
        )
        self._conn.commit()

    def list_all_verified_records(self) -> list[dict[str, Any]]:
        """Return all verified records for full SHA-256 disk integrity audits."""
        rows = self._conn.execute(
            "SELECT * FROM verified_files ORDER BY captured_at DESC"
        ).fetchall()
        return [dict(r) for r in rows]

    def get_vault_summary(self) -> dict[str, Any]:
        """Return summary statistics of this Pen Drive / MacBook vault."""
        row = self._conn.execute(
            """
            SELECT
                COUNT(*) AS total_verified,
                COALESCE(SUM(size_bytes), 0) AS total_bytes,
                SUM(CASE WHEN status = 'verified' THEN 1 ELSE 0 END) AS pending_cleanup_count,
                COALESCE(
                    SUM(CASE WHEN status = 'verified' THEN size_bytes ELSE 0 END), 0
                ) AS pending_cleanup_bytes,
                SUM(
                    CASE WHEN status = 'cleaned_from_source' THEN 1 ELSE 0 END
                ) AS already_cleaned_count,
                MIN(CASE WHEN status = 'verified' THEN substr(captured_at, 1, 10) END) AS min_date,
                MAX(CASE WHEN status = 'verified' THEN substr(captured_at, 1, 10) END) AS max_date
            FROM verified_files
            """
        ).fetchone()
        sessions = [
            dict(r)
            for r in self._conn.execute(
                "SELECT * FROM sessions ORDER BY started_at DESC LIMIT 20"
            ).fetchall()
        ]
        return {
            "archive_root": str(self.archive_root),
            "total_verified": int(row["total_verified"] or 0),
            "total_bytes": int(row["total_bytes"] or 0),
            "pending_cleanup_count": int(row["pending_cleanup_count"] or 0),
            "pending_cleanup_bytes": int(row["pending_cleanup_bytes"] or 0),
            "already_cleaned_count": int(row["already_cleaned_count"] or 0),
            "verified_min_date": row["min_date"],
            "verified_max_date": row["max_date"],
            "sessions": sessions,
        }
