"""Fixtures are invented authorities, not real judgments."""
from datetime import date

import pytest

from app.drafting.citation_guard import check_draft
from app.drafting.generator import Facts, generate
from app.research.db import connect
from app.research.ingest import ingest_text

TODAY = date(2026, 12, 14)
PARA = "1. Prolonged incarceration violates Article 21 and bail may be granted despite section 37.\n"


@pytest.fixture
def con():
    c = connect(":memory:")

    def add(id, name, cite, holding, side, text="1. Bail is not a punishment.\n2. Liberty matters.\n"):
        ingest_text(c, id=id, name=name, text=text, citation=cite, side=side)
        c.execute("UPDATE judgments SET holding=?, citation_alt=? WHERE id=?", (holding, cite, id))
        c.execute("UPDATE judg_fts SET holding=?, citation_alt=? WHERE judgment_id=?", (holding, cite, id))

    add("a", "Mohd. Test v. State", "(2023) 18 SCC 166", "s.37 and prolonged custody", "accused",
        "1. Intro.\n2. Section 37 twin conditions and reasonable grounds apply.\n3. Prolonged incarceration violates Article 21.\n")
    add("b", "Sanjay Test v. CBI", "(2012) 1 SCC 40", "bail is not punishment", "accused")
    add("c", "Union of India v. Pros Test", "(2021) 10 SCC 100", "prosecution side, s.37", "prosecution")
    add("d", "Uday Test v. State", "(2001) 5 SCC 453", "default bail", "accused")
    add("e", "Sibbia Test v. State of Punjab", "(1980) 2 SCC 565", "anticipatory bail", "accused")
    return c


def facts(**kw):
    base = dict(petitioner_name="Raju Kumar", age=30, occupation="driver", address="Hyderabad", police_station="Miyapur",
                crime_no="1", crime_year="2026", sections="20(b) NDPS", arrest_date=date(2026, 1, 1),
                substance="ganja", grams=25000)
    base.update(kw)
    return Facts(**base)


def refs_in(text):
    import re
    return set(re.findall(r"\[(P?\d+)\]", text))


def test_commercial_ndps_cites_s37_and_prolonged(con):
    d = generate(con, facts(chargesheet_filed=True), ["a", "b", "c"], today=TODAY)
    assert d["route"]["bnss"] == "s.483" and d["s37"] and d["category"] == "commercial"
    assert "Section 37 of the NDPS Act applies" in d["text"]
    assert {"1", "2"} <= refs_in(d["text"])
    assert "[P" not in d["text"].split("PRAYER")[0]  # prosecution authority never cited as support
    assert d["prosecution_authorities"][0]["name"].startswith("Union of India v. Pros")
    assert any("[P1]" in o["reply"] for o in d["objections"])
    assert d["guard"]["ok"], d["guard"]


def test_quantity_switch_changes_s37_and_limit(con):
    small = generate(con, facts(grams=3000), ["a", "b"], today=TODAY)
    big = generate(con, facts(grams=25000), ["a", "b"], today=TODAY)
    assert not small["s37"] and small["default_bail_limit_days"] == 60 and "Section 37 of the NDPS Act does not apply" in small["text"]
    assert big["s37"] and big["default_bail_limit_days"] == 180


def test_default_bail_route(con):
    d = generate(con, facts(grams=3000, arrest_date=date(2026, 9, 1)), ["d"], today=TODAY)
    assert d["route"]["bnss"] == "s.187(3)"
    assert "default bail" in d["text"].lower() and "[1]" in d["text"]


def test_anticipatory(con):
    d = generate(con, facts(arrested=False, arrest_date=None, substance=None, grams=None), ["e", "b"], today=TODAY)
    assert d["route"]["bnss"] == "s.482" and "apprehends arrest" in d["text"]


def test_missing_authority_warns_and_does_not_invent(con):
    d = generate(con, facts(), [], today=TODAY)
    assert any("No authority selected" in w for w in d["warnings"])
    assert not refs_in(d["text"])
    assert d["guard"]["ok"]


def test_blank_fields_become_placeholders(con):
    d = generate(con, Facts(), [], today=TODAY)
    assert "[[PETITIONER NAME]]" in d["text"] and "PETITIONER NAME" in d["placeholders"]


def test_paragraph_reference_is_real(con):
    d = generate(con, facts(), ["a"], today=TODAY)
    row = next(r for r in d["authorities"] if r["ground"] == "s37")
    assert row["para"] == 2  # best section-37 paragraph in the fixture


def test_unverified_warning(con):
    assert any("not yet verified" in w for w in generate(con, facts(), ["a"], today=TODAY)["warnings"])
    con.execute("UPDATE judgments SET verified=1")
    assert not any("not yet verified" in w for w in generate(con, facts(), ["a"], today=TODAY)["warnings"])


def test_guard_flags_made_up_case_and_citation(con):
    r = check_draft(con, "See Ram Prakash v. State of Mars (2031) 9 SCC 999 and Mohd. Test v. State (2023) 18 SCC 166.")
    kinds = {i.kind for i in r.issues}
    assert "unknown_case" in kinds and "unknown_citation" in kinds
    assert all("Mohd" not in i.text and "18 SCC 166" not in i.text for i in r.issues)


def test_guard_quotes_and_refs(con):
    good = check_draft(con, 'Held: "Prolonged incarceration violates Article 21." [1]', n_refs=1, allowed_ids=["a"])
    assert good.ok, good.issues
    bad = check_draft(con, 'Held: "Bail must always be granted to every single accused person." [3]', n_refs=1, allowed_ids=["a"])
    assert {"bad_quote", "bad_ref"} <= {i.kind for i in bad.issues}
