"""Card schema, validation, and the export/import batch flow used by Claude Code.

Flow:
  gapgrid extract export   -> batches/<tier>/batch_0001.jsonl  (papers needing cards)
  Claude Code (skill extract-cards) reads each batch + prompt, writes
                              cards/<tier>/batch_0001.jsonl     ({"id":..., "card": {...}} per line)
  gapgrid extract import   -> validates and stores into `cards`
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..config import Profile
from ..db import upsert_card

# 2: prompt v2 — research_object guidance from the profile, tag rules (no dimension values in tags,
#    no tag on both axes, enforced in validate)
CARD_SCHEMA_VERSION = 2

PAPER_TYPES = ["technique", "empirical", "tool", "benchmark", "survey", "vision", "theory"]

# field -> (kind, required)   kind: str | list[str] | enum | dim
FIELDS: dict[str, dict[str, tuple[str, bool]]] = {
    "light": {
        "paper_type": ("enum", True),
        "problem": ("str", True),
        "problem_tags": ("list[str]", True),
        "technique": ("str", True),
        "technique_tags": ("list[str]", True),
    },
    "full": {
        "paper_type": ("enum", True),
        "problem": ("str", True),
        "problem_tags": ("list[str]", True),
        "setting": ("str", True),
        "technique": ("str", True),
        "technique_tags": ("list[str]", True),
        "evaluation": ("str?", False),
        "contributions": ("list[str]", True),
        "limitations": ("list[str]", False),   # may be empty
    },
}

PROMPTS = Path(__file__).with_name("prompts")


class CardError(ValueError):
    pass


def validate(card: dict[str, Any], tier: str, profile: Profile) -> dict[str, Any]:
    """Validate and lightly normalize a card. Raises CardError."""
    if not isinstance(card, dict):
        raise CardError("card is not an object")
    spec = dict(FIELDS[tier])
    out: dict[str, Any] = {}
    for name, (kind, required) in spec.items():
        v = card.get(name)
        if v is None or v == "" or v == []:
            if required:
                raise CardError(f"missing required field {name}")
            out[name] = [] if kind == "list[str]" else None
            continue
        if kind == "enum":
            if v not in PAPER_TYPES:
                raise CardError(f"{name}={v!r} not in {PAPER_TYPES}")
            out[name] = v
        elif kind in ("str", "str?"):
            if not isinstance(v, str):
                raise CardError(f"{name} must be a string")
            out[name] = v.strip()
        elif kind == "list[str]":
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                raise CardError(f"{name} must be a list of strings")
            items = [x.strip() for x in v if x.strip()]
            if name.endswith("_tags"):
                items = [x.lower() for x in items][:4]
            out[name] = items
    both = set(out.get("problem_tags", [])) & set(out.get("technique_tags", []))
    if both:
        raise CardError(f"tag(s) {sorted(both)} appear in both problem_tags and technique_tags")
    # profile dimensions: each is a non-empty list of allowed values
    for dim, d in profile.dimensions.items():
        allowed = list(d["values"])
        v = card.get(dim)
        if isinstance(v, str):
            v = [v]
        if not v or not isinstance(v, list):
            raise CardError(f"missing dimension {dim}")
        bad = [x for x in v if x not in allowed]
        if bad:
            raise CardError(f"{dim} has invalid values {bad}; allowed {allowed}")
        out[dim] = sorted(set(v), key=allowed.index)
    return out


def render_prompt(tier: str, profile: Profile) -> str:
    base = (PROMPTS / f"{tier}.md").read_text(encoding="utf-8")
    dims = []
    for name, d in profile.dimensions.items():
        vals = "\n".join(f"    - `{k}`: {v}" for k, v in d["values"].items())
        guide = "".join(f"\n    {line}" for line in (d.get("guidance") or "").strip().splitlines())
        dims.append(f"- `{name}` (list, at least one): {d.get('description', '')}\n{vals}" +
                    (f"\n  Rules:{guide}" if guide else ""))
    return base.replace("{{DIMENSIONS}}", "\n".join(dims) or "(none)").replace(
        "{{PAPER_TYPES}}", ", ".join(f"`{t}`" for t in PAPER_TYPES)
    )


def pending(con, profile: Profile, tier: str, venue: str | None = None, years: tuple[int, int] | None = None):
    q = """SELECT p.id, p.title, p.venue_id, p.year, p.abstract FROM papers p
           LEFT JOIN cards c ON c.paper_id = p.id AND c.tier = ? AND c.schema_version = ?
           WHERE c.paper_id IS NULL AND p.is_full_paper = 1 AND p.abstract IS NOT NULL"""
    args: list[Any] = [tier, CARD_SCHEMA_VERSION]
    if venue:
        q += " AND p.venue_id = ?"
        args.append(venue)
    rows = con.execute(q + " ORDER BY p.year DESC, p.venue_id, p.id", args).fetchall()
    # tier is decided by year via the profile
    return [r for r in rows if profile.tier_for(r["year"]) == tier and (not years or years[0] <= r["year"] <= years[1])]


def export_batches(con, profile: Profile, tier: str, out_dir: Path, batch_size: int = 40,
                   venue: str | None = None, limit: int | None = None) -> list[Path]:
    rows = pending(con, profile, tier, venue)
    if limit:
        rows = rows[:limit]
    out_dir = Path(out_dir) / tier
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "PROMPT.md").write_text(render_prompt(tier, profile), encoding="utf-8")
    existing = sorted(out_dir.glob("batch_*.jsonl"))
    start = len(existing) + 1
    paths = []
    for i in range(0, len(rows), batch_size):
        p = out_dir / f"batch_{start + i // batch_size:04d}.jsonl"
        with p.open("w", encoding="utf-8") as f:
            for r in rows[i : i + batch_size]:
                f.write(json.dumps({"id": r["id"], "title": r["title"], "venue": r["venue_id"],
                                    "year": r["year"], "abstract": r["abstract"]}, ensure_ascii=False) + "\n")
        paths.append(p)
    return paths


def import_cards(con, profile: Profile, tier: str, files: list[Path], extractor: str = "claude-code") -> dict[str, Any]:
    ok, errors = 0, []
    known = {r["id"] for r in con.execute("SELECT id FROM papers").fetchall()}
    for fp in files:
        for ln, line in enumerate(Path(fp).read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                pid = rec["id"]
                if pid not in known:
                    raise CardError(f"unknown paper id {pid}")
                card = validate(rec["card"], tier, profile)
            except (json.JSONDecodeError, KeyError, CardError) as e:
                errors.append({"file": str(fp), "line": ln, "error": str(e)})
                continue
            upsert_card(con, pid, tier, card, CARD_SCHEMA_VERSION, extractor)
            ok += 1
    con.commit()
    return {"imported": ok, "errors": errors}
