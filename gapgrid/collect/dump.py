"""Collect paper lists from the DBLP XML dump (https://dblp.org/xml/dblp.xml.gz).

The DBLP search API sits behind a bot challenge for programmatic clients, while the
monthly/daily XML dump is the officially supported bulk route. A full pass over the dump
(~1 GB gz, ~4 GB XML) is slow, so the first pass keeps only records whose key falls under
one of the profile's DBLP prefixes (conf/icse/, journals/pacmse/, ...) and writes them to
a small cache next to the dump; later runs read the cache.

Each record is converted to the same dict shape as a search-API hit, so `dblp.keep` and
`dblp.normalize` are shared between both collectors.

Source matching:
  toc    -> the record's <url> page equals the toc key with .bht -> .html
            (e.g. db/conf/icse/icse2024.html#SmithJ24  ~  db/conf/icse/icse2024.bht)
  stream -> the record's key starts with "<stream>/" (e.g. journals/pacmse/)
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Iterable, Iterator

from ..config import Profile, Source, Venue
from . import dblp

RECORD_TAGS = {"article", "inproceedings", "proceedings", "book", "incollection",
               "phdthesis", "mastersthesis", "www", "data"}
TYPE_NAMES = {"article": "Journal Articles", "inproceedings": "Conference and Workshop Papers",
              "proceedings": "Editorship", "incollection": "Parts in Books or Collections",
              "book": "Books and Theses", "phdthesis": "Books and Theses",
              "mastersthesis": "Books and Theses", "www": "Editorship", "data": "Data and Artifacts"}

_ENTITY_RE = re.compile(r'<!ENTITY\s+(\w+)\s+"&#(\d+);"\s*>')


def load_entities(dtd: Path) -> dict[str, str]:
    """dblp.xml uses named character entities (&uuml; ...) declared in dblp.dtd."""
    return {name: chr(int(code)) for name, code in _ENTITY_RE.findall(dtd.read_text(encoding="latin-1"))}


def _text(el: ET.Element) -> str:
    # titles may contain <i>, <sub>, <sup> markup
    return "".join(el.itertext()).strip()


def record_to_info(el: ET.Element) -> dict[str, Any]:
    """Convert a dump record to the search-API `info` shape."""
    info: dict[str, Any] = {"key": el.get("key"), "type": TYPE_NAMES.get(el.tag, el.tag)}
    if el.get("publtype"):
        info["publtype"] = el.get("publtype")
        if el.get("publtype") == "informal":
            info["type"] = "Informal Publications"
    authors, ees = [], []
    for c in el:
        t = c.tag
        if t == "author":
            authors.append({"text": _text(c)})
        elif t == "ee":
            ees.append(_text(c))
        elif t == "title":
            info["title"] = _text(c)
        elif t in ("year", "pages", "number", "volume", "url", "crossref"):
            info[t] = _text(c)
        elif t in ("booktitle", "journal"):
            info["venue"] = _text(c)
    if authors:
        info["authors"] = {"author": authors}
    if ees:
        info["ee"] = ees[0] if len(ees) == 1 else ees
        for e in ees:
            m = re.search(r"doi\.org/(10\..+)$", e)
            if m:
                info["doi"] = m.group(1)
                break
    return info


def iter_dump(dump: Path, dtd: Path, prefixes: tuple[str, ...]) -> Iterator[dict[str, Any]]:
    parser = ET.XMLParser()
    parser.entity.update(load_entities(dtd))
    opener = gzip.open if dump.suffix == ".gz" else open
    with opener(dump, "rb") as f:
        ctx = ET.iterparse(f, events=("start", "end"), parser=parser)
        _, root = next(ctx)
        for event, el in ctx:
            if event != "end" or el.tag not in RECORD_TAGS:
                continue
            key = el.get("key") or ""
            if key.startswith(prefixes):
                yield record_to_info(el)
            root.clear()  # keep memory flat


def profile_prefixes(profile: Profile) -> tuple[str, ...]:
    out = set()
    for v in profile.venues:
        for s in v.sources:
            if s.kind == "toc":
                # db/conf/icse/icse{year}.bht -> conf/icse/
                for k in s.keys or [s.key]:
                    out.add("/".join(k.split("/")[1:3]) + "/")
            else:
                out.add(s.stream.rstrip("/") + "/")
    return tuple(sorted(out))


def cache_path(dump: Path, prefixes: tuple[str, ...]) -> Path:
    st = dump.stat()
    h = hashlib.sha1(json.dumps([st.st_size, int(st.st_mtime), prefixes]).encode()).hexdigest()[:10]
    return dump.with_name(f"subset-{h}.jsonl.gz")


def load_records(dump: Path, profile: Profile, dtd: Path | None = None, log=print) -> list[dict[str, Any]]:
    prefixes = profile_prefixes(profile)
    cache = cache_path(dump, prefixes)
    if cache.exists():
        with gzip.open(cache, "rt", encoding="utf-8") as f:
            return [json.loads(line) for line in f]
    dtd = dtd or dump.with_name("dblp.dtd")
    log(f"scanning {dump} for {len(prefixes)} prefixes (one-time, a few minutes)...")
    recs = []
    tmp = cache.with_suffix(".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as out:
        for info in iter_dump(dump, dtd, prefixes):
            recs.append(info)
            out.write(json.dumps(info, ensure_ascii=False) + "\n")
    tmp.rename(cache)
    log(f"cached {len(recs)} records -> {cache}")
    return recs


def _toc_pages(src: Source, year: int) -> list[str]:
    return [k.removesuffix(".bht") + ".html" for k in src.toc_keys(year)]


def matches(info: dict, src: Source, year: int) -> bool:
    if src.kind == "toc":
        url = (info.get("url") or "").split("#", 1)[0]
        return url in _toc_pages(src, year)
    if src.kind == "stream":
        return (info.get("key") or "").startswith(src.stream.rstrip("/") + "/") and \
            str(info.get("year")) == str(year)
    raise ValueError(f"unknown source kind {src.kind}")


def index_records(records: Iterable[dict]) -> dict[tuple[str, str], list[dict]]:
    """Group by (toc page or stream prefix, year) so per-venue-year lookups are cheap."""
    idx: dict[tuple[str, str], list[dict]] = {}
    for r in records:
        key = r.get("key") or ""
        page = (r.get("url") or "").split("#", 1)[0]
        if page:
            idx.setdefault(("toc", page), []).append(r)
        stream = "/".join(key.split("/")[:2]) + "/"
        idx.setdefault(("stream", stream + str(r.get("year"))), []).append(r)
    return idx


def collect_venue_year(idx: dict, profile: Profile, venue: Venue, year: int) -> tuple[list[dict], int, str]:
    src = venue.source_for(year)
    if src is None:
        return [], 0, "no-source"
    if src.kind == "toc":
        hits = [h for page in _toc_pages(src, year) for h in idx.get(("toc", page), [])]
    else:
        hits = idx.get(("stream", src.stream.rstrip("/") + "/" + str(year)), [])
    hits = [h for h in hits if matches(h, src, year)]
    kept = [dblp.normalize(h, venue, year, profile.min_pages(venue, src)) for h in hits if dblp.keep(h, src, year)]
    return kept, len(hits), "dump " + src.describe(year)
