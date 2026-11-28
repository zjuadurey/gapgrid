"""Offline end-to-end test: collect (mocked DBLP) -> enrich (mocked OpenAlex) -> export -> import -> check."""
import json
from pathlib import Path

import pytest

from gapgrid import db
from gapgrid.collect import abstracts, dblp
from gapgrid.collect.sanity import check
from gapgrid.config import load_profile
from gapgrid.extract import cards

FIX = Path(__file__).parent / "fixtures"


class FakeClient:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get_json(self, url, params=None, **kw):
        self.calls.append((url, params))
        return self.routes(url, params or {})


@pytest.fixture
def prof():
    return load_profile("se-quantum")


@pytest.fixture
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.init(c)
    return c


def test_count_pages():
    assert dblp.count_pages("101-112") == 12
    assert dblp.count_pages("12:1-12:22") == 22
    assert dblp.count_pages("7") == 1
    assert dblp.count_pages(None) is None


def test_source_switch_by_year(prof):
    fse = prof.venue("FSE")
    assert fse.source_for(2023).kind == "toc"
    assert dblp.build_query(fse.source_for(2023), 2023) == "toc:db/conf/sigsoft/fse2023.bht:"
    s = fse.source_for(2024)
    assert s.kind == "stream" and s.number == "FSE"
    assert prof.tier_for(2024) == "full" and prof.tier_for(2015) == "light"


def test_collect_filters_pacmse_issue(prof):
    data = json.loads((FIX / "dblp_pacmse_2024.json").read_text())
    client = FakeClient(lambda url, p: data)
    papers, n_hits, src = dblp.collect_venue_year(client, prof, prof.venue("FSE"), 2024)
    assert n_hits == 4
    ids = {p["id"] for p in papers}
    assert ids == {"journals/pacmse/ZhangL24", "journals/pacmse/Chen24"}  # ISSTA issue + front matter dropped
    z = next(p for p in papers if p["id"] == "journals/pacmse/ZhangL24")
    assert z["authors"] == ["Alice Zhang", "Wei Li"]
    assert z["title"].endswith("Models") and z["num_pages"] == 22 and z["is_full_paper"]
    c = next(p for p in papers if p["id"] == "journals/pacmse/Chen24")
    assert c["doi"] == "10.1145/3643001"  # recovered from ee


def test_inverted_index():
    assert abstracts.inverted_index_to_text({"world": [1], "hello": [0]}) == "hello world"


def test_end_to_end(prof, con, tmp_path):
    data = json.loads((FIX / "dblp_pacmse_2024.json").read_text())
    papers, n_hits, src = dblp.collect_venue_year(FakeClient(lambda u, p: data), prof, prof.venue("FSE"), 2024)
    db.upsert_papers(con, papers)
    db.log_collect(con, "FSE", 2024, src, n_hits, len(papers))

    oa = {"results": [{"doi": "https://doi.org/10.1145/3643000",
                       "abstract_inverted_index": {"We": [0], "repair": [1], "quantum": [2], "programs.": [3]}}]}
    stats = abstracts.enrich(con, FakeClient(lambda u, p: oa), ["openalex"])
    assert stats["openalex"] == 1 and stats["missing"] == 1

    # only the paper with an abstract is exported
    paths = cards.export_batches(con, prof, "full", tmp_path / "batches", batch_size=10)
    assert len(paths) == 1
    lines = paths[0].read_text().splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["id"] == "journals/pacmse/ZhangL24"
    prompt = (tmp_path / "batches" / "full" / "PROMPT.md").read_text()
    assert "research_object" in prompt and "{{" not in prompt

    good = {"id": "journals/pacmse/ZhangL24", "card": {
        "paper_type": "technique", "problem": "Automatically fixing bugs in quantum programs.",
        "problem_tags": ["Program Repair"], "setting": "Qiskit programs with failing tests.",
        "technique": "LLM agent with simulator feedback.", "technique_tags": ["llm agent"],
        "evaluation": None, "contributions": ["A repair approach"], "limitations": [],
        "research_object": "quantum"}}
    bad = {"id": "journals/pacmse/ZhangL24", "card": {**good["card"], "research_object": ["martian"]}}
    out = tmp_path / "cards.jsonl"
    out.write_text(json.dumps(good) + "\n" + json.dumps(bad) + "\nnot json\n")
    res = cards.import_cards(con, prof, "full", [out])
    assert res["imported"] == 1 and len(res["errors"]) == 2
    stored = json.loads(con.execute("SELECT data FROM cards").fetchone()["data"])
    assert stored["problem_tags"] == ["program repair"] and stored["research_object"] == ["quantum"]

    # after import, nothing pending for that paper
    assert cards.pending(con, prof, "full") == []

    issues = check(con, prof)
    assert any(i["venue"] == "FSE" and i["year"] == 2024 and i["level"] == "warn" for i in issues)  # 2 < 30
    assert any(i["venue"] == "*" for i in issues)  # abstract coverage 50%


def test_dump_collect(prof, tmp_path):
    from gapgrid.collect import dump

    xml = FIX / "dblp_mini.xml"
    recs = list(dump.iter_dump(xml, FIX / "dblp.dtd", dump.profile_prefixes(prof)))
    assert {r["key"] for r in recs} >= {"conf/icse/MuellerA24", "journals/pacmse/Zhang24"}
    assert not any(r["key"].startswith("journals/corr/") for r in recs)
    idx = dump.index_records(recs)

    icse, n_hits, src = dump.collect_venue_year(idx, prof, prof.venue("ICSE"), 2024)
    by_id = {p["id"]: p for p in icse}
    assert set(by_id) == {"conf/icse/MuellerA24", "conf/icse/Short24"}  # companion volume + proceedings excluded
    m = by_id["conf/icse/MuellerA24"]
    assert m["authors"] == ["Jürgen Müller", "Ann Ai"] and m["title"] == "Testing Quantum Compilers"
    assert m["doi"] == "10.1145/3597503.1" and m["is_full_paper"]
    assert not by_id["conf/icse/Short24"]["is_full_paper"]

    fse, _, src = dump.collect_venue_year(idx, prof, prof.venue("FSE"), 2024)
    assert [p["id"] for p in fse] == ["journals/pacmse/Zhang24"] and src.startswith("dump stream:")


def test_profile_rules(prof):
    icse = prof.venue("ICSE")
    assert icse.source_for(2010).toc_keys(2010) == ["db/conf/icse/icse2010-1.bht"]
    assert icse.source_for(2011).toc_keys(2011) == ["db/conf/icse/icse2011.bht"]
    fm = prof.venue("FM").source_for(2024)
    assert fm.toc_keys(2024) == ["db/conf/fm/fm2024-1.bht", "db/conf/fm/fm2024-2.bht"]
    assert dblp.build_queries(fm, 2024) == ["toc:db/conf/fm/fm2024-1.bht:", "toc:db/conf/fm/fm2024-2.bht:"]
    fse = prof.venue("FSE")
    assert prof.min_pages(fse, fse.source_for(2012)) == 0 and prof.min_pages(fse, fse.source_for(2013)) == 8
    # every rule has been checked against real data
    assert not any(s.verify for v in prof.venues for s in v.sources)


def test_check_pending_and_verified(prof, con):
    # ICSE 2026 pending -> info; ASE 2012 low but verified -> info; ASE 2013 low, unverified -> warn
    db.log_collect(con, "ICSE", 2026, "x", 0, 0)
    for y, n in [(2012, 5), (2013, 5)]:
        db.upsert_papers(con, [{"id": f"conf/kbse/P{y}_{i}", "title": "t", "authors": [], "venue_id": "ASE",
                                "year": y, "doi": None, "url": None, "pages": "1-10", "num_pages": 10,
                                "is_full_paper": True} for i in range(n)])
        db.log_collect(con, "ASE", y, "x", n, n)
    got = {(i["venue"], i["year"]): i for i in check(con, prof)}
    assert got[("ICSE", 2026)]["level"] == "info"
    assert got[("ASE", 2012)]["level"] == "info" and "verified" in got[("ASE", 2012)]["message"]
    assert got[("ASE", 2013)]["level"] == "warn"


def test_springer_source(con, monkeypatch):
    db.upsert_papers(con, [
        {"id": "conf/fm/A21", "title": "a", "authors": [], "venue_id": "FM", "year": 2021,
         "doi": "10.1007/978-3-030-90870-6_23", "url": None, "pages": "1-18", "num_pages": 18, "is_full_paper": True},
        {"id": "journals/tse/B21", "title": "b", "authors": [], "venue_id": "TSE", "year": 2021,
         "doi": "10.1109/tse.2021.1", "url": None, "pages": "1-18", "num_pages": 18, "is_full_paper": True},
    ])
    monkeypatch.setenv("SPRINGER_API_KEY", "secretkey")
    seen = []

    def route(url, p):
        seen.append(p)
        return {"records": [{"doi": "10.1007/978-3-030-90870-6_23", "abstract": "Formal verification of X."}]}

    stats = abstracts.enrich(con, FakeClient(route), ["springer"])
    assert stats["springer"] == 1 and stats["missing"] == 1
    assert len(seen) == 1 and "10.1109" not in seen[0]["q"]  # non-Springer DOIs are never sent
    row = con.execute("SELECT abstract, abstract_source FROM papers WHERE id='conf/fm/A21'").fetchone()
    assert row["abstract"] == "Formal verification of X." and row["abstract_source"] == "springer"

    class Boom:
        def get_json(self, url, params=None, **kw):
            raise RuntimeError(f"401 for url {url}?api_key={params['api_key']}")
    with pytest.raises(RuntimeError) as ei:
        abstracts.springer(Boom(), ["10.1007/x"])
    assert "secretkey" not in str(ei.value)

    monkeypatch.delenv("SPRINGER_API_KEY")
    assert abstracts.springer(FakeClient(route), ["10.1007/x"]) == {}


def test_card_rules_v2(prof):
    base = {"paper_type": "technique", "problem": "p", "problem_tags": ["program repair"], "setting": "s",
            "technique": "t", "technique_tags": ["smt solving"], "contributions": ["c"], "research_object": ["quantum"]}
    assert cards.validate(base, "full", prof)["problem_tags"] == ["program repair"]
    with pytest.raises(cards.CardError, match="both"):
        cards.validate({**base, "technique_tags": ["Program Repair", "smt solving"]}, "full", prof)
    prompt = cards.render_prompt("full", prof)
    assert "Rules:" in prompt and "Using an LLM as a tool" in prompt
    assert "never encode a dimension value" in cards.render_prompt("light", prof)
