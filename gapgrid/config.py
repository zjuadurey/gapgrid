"""Profile loading and venue/source resolution."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
PROFILES_DIR = ROOT / "profiles"


@dataclass
class Source:
    kind: str                     # toc | stream
    years: tuple[int, int | None]
    key: str | None = None        # toc key template
    stream: str | None = None     # e.g. journals/tse
    number: str | None = None     # exact issue number filter
    number_prefix: str | None = None
    verify: bool = False

    def covers(self, year: int) -> bool:
        lo, hi = self.years
        return year >= lo and (hi is None or year <= hi)

    def describe(self, year: int) -> str:
        if self.kind == "toc":
            return f"toc:{self.key.format(year=year)}"
        s = f"stream:{self.stream}"
        if self.number:
            s += f" number={self.number}"
        if self.number_prefix:
            s += f" number^={self.number_prefix}"
        return s


@dataclass
class Venue:
    id: str
    type: str
    sources: list[Source]
    expected_per_year: tuple[int, int] = (0, 10_000)
    min_pages: int | None = None
    notes: str = ""

    def source_for(self, year: int) -> Source | None:
        for s in self.sources:
            if s.covers(year):
                return s
        return None


@dataclass
class Profile:
    name: str
    years: tuple[int, int]
    venues: list[Venue]
    tiers: list[dict[str, Any]]
    dimensions: dict[str, Any]
    default_min_pages: int = 8
    abstract_sources: list[str] = field(default_factory=lambda: ["openalex"])
    contact_email: str = ""
    raw: dict[str, Any] = field(default_factory=dict)

    def venue(self, vid: str) -> Venue:
        for v in self.venues:
            if v.id.lower() == vid.lower():
                return v
        raise KeyError(f"unknown venue {vid!r}; known: {[v.id for v in self.venues]}")

    def tier_for(self, year: int) -> str:
        for t in self.tiers:
            lo, hi = t["years"]
            if year >= lo and (hi is None or year <= hi):
                return t["tier"]
        return "light"

    def min_pages(self, venue: Venue) -> int:
        return venue.min_pages if venue.min_pages is not None else self.default_min_pages


def load_profile(name_or_path: str) -> Profile:
    p = Path(name_or_path)
    if not p.exists():
        p = PROFILES_DIR / f"{name_or_path}.yaml"
    data = yaml.safe_load(p.read_text(encoding="utf-8"))
    venues = []
    for v in data["venues"]:
        sources = [
            Source(
                kind=s["kind"],
                years=(s["years"][0], s["years"][1]),
                key=s.get("key"),
                stream=s.get("stream"),
                number=s.get("number"),
                number_prefix=s.get("number_prefix"),
                verify=bool(s.get("verify", False)),
            )
            for s in v["sources"]
        ]
        venues.append(
            Venue(
                id=v["id"],
                type=v.get("type", "conference"),
                sources=sources,
                expected_per_year=tuple(v.get("expected_per_year", [0, 10_000])),
                min_pages=v.get("min_pages"),
                notes=v.get("notes", ""),
            )
        )
    return Profile(
        name=data["name"],
        years=tuple(data["years"]),
        venues=venues,
        tiers=data.get("extraction_tiers", []),
        dimensions=data.get("dimensions", {}),
        default_min_pages=data.get("default_min_pages", 8),
        abstract_sources=data.get("abstract_sources", ["openalex"]),
        contact_email=data.get("contact_email", "") or "",
        raw=data,
    )
