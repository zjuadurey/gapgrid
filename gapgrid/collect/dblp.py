"""Collect paper lists from DBLP's search API.

Two source kinds (see profiles/*.yaml):
  toc    -> q = "toc:<bht key>:"                  (one conference volume)
  stream -> q = "stream:streams/<stream>: year:<y>:"  (journal stream, filtered by year)

For PACM journals (PACMSE / PACMPL) conferences are distinguished by issue number
("FSE", "ISSTA", "POPL", "PLDI", "OOPSLA1"...), filtered client-side.

NOTE: the DBLP query syntax for `stream:` + `year:` is the part most likely to need
adjustment against the live API; parse/filter logic is tested offline.
"""
from __future__ import annotations

import re
from typing import Any, Iterator

from ..config import Profile, Source, Venue
from .http import Client

API = "https://dblp.org/search/publ/api"
PAGE = 1000          # DBLP max hits per request
MAX_OFFSET = 10_000  # DBLP hard limit on f + h

SKIP_TYPES = {"Editorship", "Informal and Other Publications", "Informal Publications"}


def build_queries(src: Source, year: int) -> list[str]:
    if src.kind == "toc":
        return [f"toc:{k}:" for k in src.toc_keys(year)]
    if src.kind == "stream":
        return [f"stream:streams/{src.stream}: year:{year}:"]
    raise ValueError(f"unknown source kind {src.kind}")


def build_query(src: Source, year: int) -> str:
    return build_queries(src, year)[0]


def fetch_hits(client: Client, query: str) -> Iterator[dict[str, Any]]:
    f = 0
    while True:
        data = client.get_json(API, params={"q": query, "format": "json", "h": PAGE, "f": f})
        hits = data.get("result", {}).get("hits", {})
        total = int(hits.get("@total", 0))
        batch = hits.get("hit", []) or []
        for h in batch:
            yield h.get("info", {})
        f += len(batch)
        if not batch or f >= total or f + PAGE > MAX_OFFSET:
            break


_PAGE_RE = re.compile(r"(?:(\d+):)?(\d+)\s*[-–]\s*(?:(\d+):)?(\d+)")


def count_pages(pages: str | None) -> int | None:
    """'101-112' -> 12;  '12:1-12:24' (PACM article pages) -> 24;  '5' -> 1."""
    if not pages:
        return None
    m = _PAGE_RE.search(pages)
    if m:
        start, end = int(m.group(2)), int(m.group(4))
        if end >= start:
            return end - start + 1
        return None
    if re.fullmatch(r"\s*(?:\d+:)?\d+\s*", pages):
        return 1
    return None


def _authors(info: dict) -> list[str]:
    a = (info.get("authors") or {}).get("author", [])
    if isinstance(a, dict):
        a = [a]
    out = []
    for x in a:
        name = x.get("text") if isinstance(x, dict) else str(x)
        # DBLP disambiguates homonyms with a 4-digit suffix: "Wei Li 0001"
        out.append(re.sub(r"\s\d{4}$", "", name or "").strip())
    return out


def _doi(info: dict) -> str | None:
    if info.get("doi"):
        return info["doi"].lower()
    ee = info.get("ee")
    ees = ee if isinstance(ee, list) else [ee] if ee else []
    for e in ees:
        m = re.search(r"doi\.org/(10\..+)$", e or "")
        if m:
            return m.group(1).lower()
    return None


def normalize(info: dict, venue: Venue, year: int, min_pages: int) -> dict[str, Any]:
    n = count_pages(info.get("pages"))
    title = re.sub(r"\.$", "", (info.get("title") or "").strip())
    return {
        "id": info["key"],
        "title": title,
        "authors": _authors(info),
        "venue_id": venue.id,
        "year": int(info.get("year") or year),
        "doi": _doi(info),
        "url": info.get("ee") if isinstance(info.get("ee"), str) else (info.get("ee") or [None])[0],
        "pages": info.get("pages"),
        "num_pages": n,
        # 页数未知时保留（期刊常见），由人工或后续规则判断
        "is_full_paper": n is None or n >= min_pages,
        "raw": info,
    }


def keep(info: dict, src: Source, year: int) -> bool:
    if info.get("type") in SKIP_TYPES:
        return False
    if not info.get("key") or not info.get("title"):
        return False
    try:
        if int(info.get("year", year)) != year:
            return False
    except ValueError:
        return False
    number = str(info.get("number") or "")
    if src.number and number != src.number:
        return False
    if src.number_prefix and not number.startswith(src.number_prefix):
        return False
    # 剔除前言、目录、勘误等
    t = (info.get("title") or "").lower()
    if re.match(r"^(front matter|frontmatter|table of contents|editorial|erratum|corrigendum|message from|welcome)", t):
        return False
    return True


def collect_venue_year(client: Client, profile: Profile, venue: Venue, year: int) -> tuple[list[dict], int, str]:
    src = venue.source_for(year)
    if src is None:
        return [], 0, "no-source"
    hits = [h for q in build_queries(src, year) for h in fetch_hits(client, q)]
    kept = [normalize(h, venue, year, profile.min_pages(venue, src)) for h in hits if keep(h, src, year)]
    return kept, len(hits), src.describe(year)
