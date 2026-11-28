"""Fill in abstracts by DOI from OpenAlex, falling back to Semantic Scholar."""
from __future__ import annotations

from typing import Iterable

from .http import Client

OPENALEX = "https://api.openalex.org/works"
S2_BATCH = "https://api.semanticscholar.org/graph/v1/paper/batch"


def inverted_index_to_text(inv: dict[str, list[int]] | None) -> str | None:
    if not inv:
        return None
    pos: dict[int, str] = {}
    for word, idxs in inv.items():
        for i in idxs:
            pos[i] = word
    return " ".join(pos[i] for i in sorted(pos)) or None


def _chunks(xs: list, n: int) -> Iterable[list]:
    for i in range(0, len(xs), n):
        yield xs[i : i + n]


def openalex(client: Client, dois: list[str], email: str = "") -> dict[str, str]:
    """Return {doi: abstract} for DOIs OpenAlex has an abstract for."""
    out: dict[str, str] = {}
    for chunk in _chunks(dois, 50):
        params = {
            "filter": "doi:" + "|".join(chunk),
            "per-page": 50,
            "select": "doi,abstract_inverted_index",
        }
        if email:
            params["mailto"] = email
        data = client.get_json(OPENALEX, params=params)
        for w in data.get("results", []):
            doi = (w.get("doi") or "").lower().replace("https://doi.org/", "")
            text = inverted_index_to_text(w.get("abstract_inverted_index"))
            if doi and text:
                out[doi] = text
    return out


def semantic_scholar(client: Client, dois: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for chunk in _chunks(dois, 400):
        data = client.post_json(
            S2_BATCH,
            params={"fields": "externalIds,abstract"},
            json={"ids": [f"DOI:{d}" for d in chunk]},
        )
        for d, item in zip(chunk, data):
            if item and item.get("abstract"):
                out[d] = item["abstract"]
    return out


def enrich(con, client: Client, sources: list[str], email: str = "", limit: int | None = None,
           chunk: int = 500, log=None) -> dict[str, int]:
    """Fill abstracts; commits after every `chunk` DOIs so an interrupted run keeps its progress."""
    rows = con.execute(
        "SELECT id, doi FROM papers WHERE abstract IS NULL AND doi IS NOT NULL AND is_full_paper = 1"
        + (f" LIMIT {int(limit)}" if limit else "")
    ).fetchall()
    by_doi = {r["doi"]: r["id"] for r in rows}
    stats = {"todo": len(by_doi), **{s: 0 for s in sources}, "missing": 0}
    todo = list(by_doi)
    for i, part in enumerate(_chunks(todo, chunk)):
        remaining = part
        for src in sources:
            if not remaining:
                break
            if src == "openalex":
                found = openalex(client, remaining, email)
            elif src == "semantic_scholar":
                found = semantic_scholar(client, remaining)
            else:
                raise ValueError(f"unknown abstract source {src}")
            for doi, text in found.items():
                if doi in by_doi:
                    con.execute(
                        "UPDATE papers SET abstract = ?, abstract_source = ? WHERE id = ?",
                        (text, src, by_doi[doi]),
                    )
            stats[src] += len(found)
            remaining = [d for d in remaining if d not in found]
        con.commit()
        stats["missing"] += len(remaining)
        if log:
            log(f"  {min((i + 1) * chunk, len(todo))}/{len(todo)}  " +
                "  ".join(f"{k}={v}" for k, v in stats.items() if k != "todo"))
    return stats
