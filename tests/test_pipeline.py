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
