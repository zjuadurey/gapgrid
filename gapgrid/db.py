"""SQLite access helpers."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

SCHEMA = Path(__file__).with_name("schema.sql")
SCHEMA_VERSION = 1
DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "gapgrid.db"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path: str | Path = DEFAULT_DB) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    return con


def init(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA.read_text(encoding="utf-8"))
    con.execute(
        "INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', ?)",
        (str(SCHEMA_VERSION),),
    )
    con.commit()


def upsert_papers(con: sqlite3.Connection, papers: Iterable[dict[str, Any]]) -> int:
    """Insert or update papers; never overwrites an existing abstract with NULL."""
    n = 0
    for p in papers:
        con.execute(
            """
            INSERT INTO papers (id, title, authors, venue_id, year, doi, url, pages,
                                num_pages, is_full_paper, raw, collected_at)
            VALUES (:id, :title, :authors, :venue_id, :year, :doi, :url, :pages,
                    :num_pages, :is_full_paper, :raw, :collected_at)
            ON CONFLICT(id) DO UPDATE SET
                title=excluded.title, authors=excluded.authors, venue_id=excluded.venue_id,
                year=excluded.year, doi=COALESCE(excluded.doi, papers.doi),
                url=excluded.url, pages=excluded.pages, num_pages=excluded.num_pages,
                is_full_paper=excluded.is_full_paper, raw=excluded.raw
            """,
            {
                **p,
                "authors": json.dumps(p["authors"], ensure_ascii=False),
                "raw": json.dumps(p.get("raw", {}), ensure_ascii=False),
                "is_full_paper": int(p.get("is_full_paper", True)),
                "collected_at": now(),
            },
        )
        n += 1
    con.commit()
    return n


def log_collect(con, venue_id: str, year: int, source: str, n_hits: int, n_kept: int) -> None:
    con.execute(
        "INSERT OR REPLACE INTO collect_log VALUES (?, ?, ?, ?, ?, ?)",
        (venue_id, year, source, n_hits, n_kept, now()),
    )
    con.commit()


def set_abstract(con, paper_id: str, abstract: str, source: str) -> None:
    con.execute(
        "UPDATE papers SET abstract = ?, abstract_source = ? WHERE id = ?",
        (abstract, source, paper_id),
    )


def upsert_card(con, paper_id: str, tier: str, data: dict, schema_version: int, extractor: str) -> None:
    con.execute(
        """INSERT OR REPLACE INTO cards (paper_id, tier, schema_version, data, extractor, created_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (paper_id, tier, schema_version, json.dumps(data, ensure_ascii=False), extractor, now()),
    )
