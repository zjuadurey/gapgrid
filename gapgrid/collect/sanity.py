"""Sanity checks on collected data: catch broken DBLP rules before they silently create fake gaps."""
from __future__ import annotations

from statistics import median

from ..config import Profile


def check(con, profile: Profile) -> list[dict]:
    """Return a list of issues: {venue, year, level, message}."""
    issues: list[dict] = []
    logs = {
        (r["venue_id"], r["year"]): r
        for r in con.execute("SELECT * FROM collect_log").fetchall()
    }
    counts = {
        (r["venue_id"], r["year"]): r["n"]
        for r in con.execute(
            "SELECT venue_id, year, COUNT(*) n FROM papers WHERE is_full_paper=1 GROUP BY venue_id, year"
        ).fetchall()
    }
    y0, y1 = profile.years
    for v in profile.venues:
        lo, hi = v.expected_per_year
        series = []
        for y in range(y0, y1 + 1):
            if v.source_for(y) is None:
                continue
            if (v.id, y) not in logs:
                issues.append({"venue": v.id, "year": y, "level": "info", "message": "not collected yet"})
                continue
            n = counts.get((v.id, y), 0)
            series.append((y, n))
            src = v.source_for(y)
            tag = " [rule marked verify]" if src and src.verify else ""
            if n == 0 and y in v.pending:
                issues.append({"venue": v.id, "year": y, "level": "info",
                               "message": "0 papers; year marked pending (not yet indexed by DBLP)"})
            elif n == 0 and lo > 0:
                issues.append({"venue": v.id, "year": y, "level": "error",
                               "message": f"0 full papers (source {logs[(v.id, y)]['source']}){tag}"})
            elif n < lo:
                issues.append({"venue": v.id, "year": y, "level": "warn",
                               "message": f"{n} full papers < expected min {lo}{tag}"})
            elif n > hi:
                issues.append({"venue": v.id, "year": y, "level": "warn",
                               "message": f"{n} full papers > expected max {hi} (short papers leaking in?){tag}"})
        # 和相邻年份比：骤降一半以上通常说明规则换代时出错
        nz = [n for _, n in series if n > 0]
        if len(nz) >= 3:
            med = median(nz)
            for y, n in series:
                if 0 < n < 0.5 * med:
                    issues.append({"venue": v.id, "year": y, "level": "warn",
                                   "message": f"{n} papers is < 50% of venue median {med:.0f}"})
    # 按 venue 的摘要覆盖率：总体达标时，单个 venue 的缺口（如 Springer LNCS）容易被掩盖
    for r in con.execute(
        "SELECT venue_id, COUNT(*) n, SUM(abstract IS NOT NULL) a FROM papers WHERE is_full_paper=1 GROUP BY venue_id"
    ).fetchall():
        cov = (r["a"] or 0) / r["n"]
        if cov < 0.7:
            issues.append({"venue": r["venue_id"], "year": 0, "level": "warn",
                           "message": f"abstract coverage {cov:.0%} ({r['a'] or 0}/{r['n']})"})
    # 人工核对过的 venue-年份：问题降为 info，并附上核对说明
    for i in issues:
        try:
            note = profile.venue(i["venue"]).verified.get(i["year"])
        except KeyError:
            note = None
        if note and i["level"] in ("warn", "error"):
            i["level"] = "info"
            i["message"] += f" — verified: {note}"
    # 摘要覆盖率
    r = con.execute(
        "SELECT COUNT(*) n, SUM(abstract IS NOT NULL) a FROM papers WHERE is_full_paper=1"
    ).fetchone()
    if r["n"]:
        cov = (r["a"] or 0) / r["n"]
        if cov < 0.9:
            issues.append({"venue": "*", "year": 0, "level": "warn" if cov > 0.5 else "error",
                           "message": f"abstract coverage {cov:.0%} ({r['a'] or 0}/{r['n']})"})
    return issues
