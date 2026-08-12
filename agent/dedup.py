"""
dedup.py — SQLite-backed state tracker.

Two tables:
  seen_jobs   — one row per discovered posting; prevents re-processing the
                same posting across runs.
  crawl_log   — one row per seed-list entry; records when it was last searched
                so we don't hammer the same career page every run.
"""

import hashlib
import sqlite3
import logging
from datetime import datetime, timedelta
from pathlib import Path

logger = logging.getLogger(__name__)


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path) -> None:
    """Create tables if they don't exist yet."""
    with _connect(db_path) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS seen_jobs (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                job_hash    TEXT    UNIQUE NOT NULL,
                company     TEXT    NOT NULL,
                title       TEXT    NOT NULL,
                location    TEXT,
                url         TEXT,
                fit_score   TEXT,
                cv_track    TEXT,
                first_seen  TEXT    NOT NULL,
                status      TEXT    DEFAULT 'pending_review'
                -- status values:
                --   pending_review  → found, not yet written to Excel
                --   added           → written to Excel with "To Apply"
                --   skipped_weak    → fit score too low, not added
                --   expired         → posting no longer live
            );

            CREATE TABLE IF NOT EXISTS crawl_log (
                company         TEXT PRIMARY KEY,
                source_list     TEXT,
                careers_url     TEXT,
                last_crawled    TEXT,
                postings_found  INTEGER DEFAULT 0,
                crawl_status    TEXT DEFAULT 'pending'
                -- crawl_status: pending / ok / no_openings / error
            );
        """)
    logger.debug("DB initialised at %s", db_path)


# ── Job deduplication ─────────────────────────────────────────────────────────

def make_job_hash(company: str, title: str, location: str) -> str:
    """Stable hash used as the dedup key for a posting."""
    raw = f"{company.lower().strip()}|{title.lower().strip()}|{location.lower().strip()}"
    return hashlib.md5(raw.encode()).hexdigest()


def is_seen(db_path: Path, job_hash: str) -> bool:
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT 1 FROM seen_jobs WHERE job_hash = ?", (job_hash,)
        ).fetchone()
    return row is not None


def mark_seen(db_path: Path, job_hash: str, company: str, title: str,
              location: str, url: str, fit_score: str, cv_track: str,
              status: str = "pending_review") -> None:
    now = datetime.utcnow().isoformat(timespec="seconds")
    with _connect(db_path) as conn:
        conn.execute("""
            INSERT OR IGNORE INTO seen_jobs
                (job_hash, company, title, location, url, fit_score, cv_track, first_seen, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (job_hash, company, title, location, url, fit_score, cv_track, now, status))


def update_job_status(db_path: Path, job_hash: str, status: str) -> None:
    with _connect(db_path) as conn:
        conn.execute(
            "UPDATE seen_jobs SET status = ? WHERE job_hash = ?", (status, job_hash)
        )


# ── Crawl log ─────────────────────────────────────────────────────────────────

def upsert_crawl_log(db_path: Path, company: str, source_list: str,
                     careers_url: str) -> None:
    """Register a company in the crawl log if not already present."""
    with _connect(db_path) as conn:
        conn.execute("""
            INSERT OR IGNORE INTO crawl_log (company, source_list, careers_url)
            VALUES (?, ?, ?)
        """, (company, source_list, careers_url))


def should_crawl(db_path: Path, company: str, recrawl_after_days: int) -> bool:
    """Return True if the company hasn't been crawled recently."""
    if recrawl_after_days == 0:
        return True
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT last_crawled FROM crawl_log WHERE company = ?", (company,)
        ).fetchone()
    if row is None or row["last_crawled"] is None:
        return True
    last = datetime.fromisoformat(row["last_crawled"])
    return datetime.utcnow() - last > timedelta(days=recrawl_after_days)


def update_crawl_log(db_path: Path, company: str, status: str,
                     postings_found: int) -> None:
    now = datetime.utcnow().isoformat(timespec="seconds")
    with _connect(db_path) as conn:
        conn.execute("""
            UPDATE crawl_log
            SET last_crawled   = ?,
                crawl_status   = ?,
                postings_found = ?
            WHERE company = ?
        """, (now, status, postings_found, company))


def get_pending_companies(db_path: Path, recrawl_after_days: int,
                          limit: int) -> list[dict]:
    """Return companies due for crawling, oldest-crawled first."""
    with _connect(db_path) as conn:
        rows = conn.execute("""
            SELECT company, source_list, careers_url, last_crawled
            FROM crawl_log
            WHERE last_crawled IS NULL
               OR datetime(last_crawled) < datetime('now', ?)
            ORDER BY last_crawled ASC NULLS FIRST
            LIMIT ?
        """, (f"-{recrawl_after_days} days", limit)).fetchall()
    return [dict(r) for r in rows]
