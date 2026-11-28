"""gapgrid command-line interface.

  gapgrid init                                  create the database
  gapgrid collect [--venue ICSE] [--year 2023]  fetch paper lists from DBLP (XML dump, or --api)
  gapgrid enrich [--limit N]                    fill in abstracts (OpenAlex -> Semantic Scholar)
  gapgrid check                                 sanity-check counts and abstract coverage
  gapgrid stats                                 papers / abstracts / cards per venue
  gapgrid extract export --tier full            write batches for Claude Code
  gapgrid extract import --tier full FILES...   validate and store cards
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import db
from .config import load_profile


def _con(args):
    con = db.connect(args.db)
    db.init(con)
    return con


def cmd_init(args):
    _con(args)
    print(f"initialized {args.db}")


def cmd_collect(args):
    from .collect import dblp, dump
    from .collect.http import Client

    prof = load_profile(args.profile)
    con = _con(args)
    dump_path = Path(args.dump)
    if not args.api and dump_path.exists():
        idx = dump.index_records(dump.load_records(dump_path, prof))
        collect_venue_year = lambda p, v, y: dump.collect_venue_year(idx, p, v, y)  # noqa: E731
    else:
        if not args.api:
            print(f"no DBLP dump at {dump_path}; falling back to the search API "
                  f"(download https://dblp.org/xml/dblp.xml.gz + dblp.dtd there)", file=sys.stderr)
        client = Client(min_interval=args.interval)
        collect_venue_year = lambda p, v, y: dblp.collect_venue_year(client, p, v, y)  # noqa: E731
    venues = [prof.venue(args.venue)] if args.venue else prof.venues
    y0, y1 = prof.years
    years = [args.year] if args.year else list(range(y0, y1 + 1))
    for v in venues:
        for y in years:
            if v.source_for(y) is None:
                continue
            if not args.force and con.execute(
                "SELECT 1 FROM collect_log WHERE venue_id=? AND year=?", (v.id, y)
            ).fetchone():
                continue
            try:
                papers, n_hits, src = collect_venue_year(prof, v, y)
            except Exception as e:  # keep going; `check` will report missing years
                print(f"  {v.id} {y}: ERROR {e}", file=sys.stderr)
                continue
            db.upsert_papers(con, papers)
            full = sum(p["is_full_paper"] for p in papers)
            db.log_collect(con, v.id, y, src, n_hits, len(papers))
            print(f"  {v.id:7} {y}  hits={n_hits:5}  kept={len(papers):5}  full={full:5}  [{src}]")


def cmd_enrich(args):
    from .collect.abstracts import enrich
    from .collect.http import Client

    prof = load_profile(args.profile)
    con = _con(args)
    stats = enrich(con, Client(min_interval=args.interval), prof.abstract_sources, prof.contact_email,
                   args.limit, log=lambda m: print(m, flush=True))
    print(json.dumps(stats, indent=2))


def cmd_check(args):
    from .collect.sanity import check

    prof = load_profile(args.profile)
    issues = check(_con(args), prof)
    if args.level != "info":
        issues = [i for i in issues if i["level"] != "info"]
    for i in issues:
        print(f"[{i['level']:5}] {i['venue']:7} {i['year'] or '':4}  {i['message']}")
    print(f"{len(issues)} issue(s)")
    sys.exit(1 if any(i["level"] == "error" for i in issues) else 0)


def cmd_stats(args):
    con = _con(args)
    rows = con.execute(
        """SELECT p.venue_id v, COUNT(*) n, SUM(p.is_full_paper) nfull, SUM(p.abstract IS NOT NULL) abs,
                  SUM(EXISTS(SELECT 1 FROM cards c WHERE c.paper_id=p.id)) cards,
                  MIN(p.year) y0, MAX(p.year) y1
           FROM papers p GROUP BY p.venue_id ORDER BY p.venue_id"""
    ).fetchall()
    print(f"{'venue':8}{'years':>12}{'papers':>8}{'full':>7}{'abstr':>7}{'cards':>7}")
    for r in rows:
        print(f"{r['v']:8}{r['y0']:>7}-{r['y1']:<4}{r['n']:>8}{r['nfull']:>7}{r['abs']:>7}{r['cards']:>7}")


def cmd_extract_export(args):
    from .extract.cards import export_batches

    prof = load_profile(args.profile)
    paths = export_batches(_con(args), prof, args.tier, Path(args.out), args.batch_size, args.venue, args.limit)
    print(f"wrote {len(paths)} batch file(s) to {Path(args.out) / args.tier}")
    for p in paths[:5]:
        print("  ", p)


def cmd_extract_import(args):
    from .extract.cards import import_cards

    prof = load_profile(args.profile)
    res = import_cards(_con(args), prof, args.tier, [Path(f) for f in args.files])
    print(f"imported {res['imported']} card(s), {len(res['errors'])} error(s)")
    for e in res["errors"][:20]:
        print(f"  {e['file']}:{e['line']}  {e['error']}")
    sys.exit(1 if res["errors"] else 0)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="gapgrid")
    ap.add_argument("--db", default=str(db.DEFAULT_DB))
    ap.add_argument("--profile", default="se-quantum")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init").set_defaults(fn=cmd_init)

    p = sub.add_parser("collect")
    p.add_argument("--venue")
    p.add_argument("--year", type=int)
    p.add_argument("--force", action="store_true", help="re-fetch venue-years already collected")
    p.add_argument("--interval", type=float, default=1.5, help="seconds between requests (API only)")
    p.add_argument("--dump", default=str(db.DEFAULT_DB.parent / "dblp" / "dblp.xml.gz"),
                   help="DBLP XML dump; used when present (dblp.dtd must sit next to it)")
    p.add_argument("--api", action="store_true", help="use the DBLP search API instead of the dump")
    p.set_defaults(fn=cmd_collect)

    p = sub.add_parser("enrich")
    p.add_argument("--limit", type=int)
    p.add_argument("--interval", type=float, default=1.0)
    p.set_defaults(fn=cmd_enrich)

    p = sub.add_parser("check")
    p.add_argument("--level", choices=["info", "warn"], default="warn")
    p.set_defaults(fn=cmd_check)

    sub.add_parser("stats").set_defaults(fn=cmd_stats)

    ex = sub.add_parser("extract").add_subparsers(dest="excmd", required=True)
    p = ex.add_parser("export")
    p.add_argument("--tier", choices=["full", "light"], required=True)
    p.add_argument("--out", default="data/batches")
    p.add_argument("--batch-size", type=int, default=40)
    p.add_argument("--venue")
    p.add_argument("--limit", type=int)
    p.set_defaults(fn=cmd_extract_export)
    p = ex.add_parser("import")
    p.add_argument("--tier", choices=["full", "light"], required=True)
    p.add_argument("files", nargs="+")
    p.set_defaults(fn=cmd_extract_import)

    args = ap.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
