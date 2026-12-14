"""Fixtures are short invented texts, not real judgments."""
import pytest

from app.research.db import connect
from app.research.ingest import guess_side, ingest_text, split_paragraphs, tag_text
from app.research.search import find_case, get_paragraph, search

NDPS_LONG = """IN THE SUPREME COURT OF INDIA
CRIMINAL APPEAL
1. Leave granted.
2. The appellant is in custody for over three years under the Narcotic Drugs and Psychotropic Substances Act.
3. Section 37 of the NDPS Act imposes twin conditions. However, prolonged incarceration violates Article 21
of the Constitution, and the Court may grant bail despite section 37 when trial is not likely to conclude.
4. Considering the period of custody and the bail prayer, bail is granted. Bail conditions apply. The appeal is allowed.
"""

DEFAULT = """1. The question is whether the accused is entitled to default bail under section 167(2) of the Code.
2. Charge sheet was not filed within ninety days. Statutory bail is an indefeasible right.
3. The accused is entitled to bail.
"""

OTHER = """1. This appeal concerns a property dispute between two brothers over a partition deed.
2. The suit is decreed.
"""


@pytest.fixture
def con():
    c = connect(":memory:")
    ingest_text(c, id="a", name="Alpha v. State", text=NDPS_LONG, citation="[2023] 1 SCR 1", court="Supreme Court of India",
                date="2023-05-01", side="accused")
    ingest_text(c, id="b", name="Beta v. Union", text=DEFAULT, court="Supreme Court of India", side="accused")
    ingest_text(c, id="c", name="Gamma v. Delta", text=OTHER, court="Supreme Court of India")
    return c


def test_paragraph_split_sequential_only():
    paras = dict(split_paragraphs(NDPS_LONG))
    assert paras[0].startswith("IN THE SUPREME COURT")
    assert set(paras) == {0, 1, 2, 3, 4}
    assert "violates Article 21 of the Constitution" in paras[3]  # wrapped line stays in para 3


def test_split_ignores_out_of_order_numbers():
    paras = dict(split_paragraphs("1. First.\n2. Second.\n2020. A year.\n3. Third.\n"))
    assert set(paras) == {1, 2, 3}


def test_tags():
    assert {"ndps", "s37", "prolonged", "art21", "bail"} <= set(tag_text(NDPS_LONG))
    assert "default" in tag_text(DEFAULT)
    assert tag_text(OTHER) == []


def test_guess_side():
    assert guess_side("X", "STATE OF TELANGANA", "Appeal(s) dismissed") == "prosecution"
    assert guess_side("X", "STATE OF TELANGANA", "Appeal(s) allowed") == "accused"
    assert guess_side("STATE OF BIHAR", "X", "Appeal(s) allowed") == "prosecution"
    assert guess_side("UNION OF INDIA", "X", "Appeal(s) dismissed") == "accused"
    assert guess_side("X", "Y", "") is None


def test_known_queries(con):
    r = search(con, "section 37 prolonged custody")
    assert r[0]["name"] == "Alpha v. State"
    assert r[0]["paragraphs"][0]["para_no"] in (2, 3, 4)
    assert search(con, "default bail charge sheet")[0]["name"] == "Beta v. Union"


def test_filters(con):
    assert [c["name"] for c in search(con, "bail", tag="default")] == ["Beta v. Union"]
    assert search(con, "bail", tag="ndps")[0]["name"] == "Alpha v. State"
    assert search(con, "partition deed", tag="ndps") == []
    assert {c["name"] for c in search(con, "bail", side="accused")} == {"Alpha v. State", "Beta v. Union"}


def test_or_fallback(con):
    assert search(con, "partition ganja")[0]["name"] == "Gamma v. Delta"


def test_odd_input_does_not_crash(con):
    assert search(con, '""') == []
    assert search(con, "section 37) OR (") is not None
    assert search(con, 'NEAR("x" "y")') is not None


def test_find_case_and_paragraph(con):
    assert find_case(con, "Alpha")[0]["id"] == "a"
    assert find_case(con, "2023 SCR")[0]["id"] == "a"
    assert "twin conditions" in get_paragraph(con, "a", 3)
    assert get_paragraph(con, "a", 99) is None


def test_reingest_keeps_holding_and_verified(con):
    con.execute("UPDATE judgments SET holding='H', verified=1 WHERE id='a'")
    ingest_text(con, id="a", name="Alpha v. State", text=NDPS_LONG)
    r = con.execute("SELECT holding, verified FROM judgments WHERE id='a'").fetchone()
    assert (r["holding"], r["verified"]) == ("H", 1)
    assert con.execute("SELECT count(*) c FROM paragraphs WHERE judgment_id='a'").fetchone()["c"] == 5


def test_s37_tag_needs_ndps():
    assert "s37" not in tag_text("Under section 37 of the PMLA the twin conditions apply.")
    assert "s37" in tag_text("Under section 37 of the NDPS Act the twin conditions apply.")


def test_tag_boost_ranks_tagged_case_first():
    c = connect(":memory:")
    ingest_text(c, id="x", name="Plain", text="1. Custody was prolonged. Section 37 was argued at length.\n")
    ingest_text(c, id="y", name="Tagged", text="1. The NDPS Act applies. Section 37 twin conditions. Custody.\n")
    r = search(c, "section 37 ndps custody")
    assert r[0]["name"] == "Tagged"


def test_result_has_id_and_marked_snippet(con):
    r = search(con, "default bail")[0]
    assert r["id"] == "b"
    assert "\x01" in r["paragraphs"][0]["snippet"] and "\x02" in r["paragraphs"][0]["snippet"]
