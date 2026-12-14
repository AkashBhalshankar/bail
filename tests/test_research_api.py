import pytest
from fastapi.testclient import TestClient

from app import config
from app.api import app
from app.research.db import connect
from app.research.ingest import ingest_text

c = TestClient(app)


@pytest.fixture(autouse=True)
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    con = connect()
    ingest_text(con, id="a", name="Alpha v. State", court="Supreme Court of India",
                text="1. Section 37 NDPS twin conditions.\n2. Prolonged custody violates Article 21. Bail granted.\n")
    con.close()


def test_search():
    r = c.get("/api/research/search", params={"q": "section 37 custody", "tag": "ndps"}).json()["results"]
    assert r[0]["name"] == "Alpha v. State" and r[0]["paragraphs"]


def test_case_and_paragraph():
    assert c.get("/api/research/case", params={"name": "Alpha"}).json()["results"][0]["id"] == "a"
    assert "Article 21" in c.get("/api/research/paragraph/a/2").json()["text"]
    assert c.get("/api/research/paragraph/a/9").status_code == 404


def test_short_query_rejected():
    assert c.get("/api/research/search", params={"q": "x"}).status_code == 422


def test_verify_roundtrip_and_holding():
    r = c.post("/api/research/verify", json={"id": "a", "verified": True, "advocate": "Adv. Test", "holding": "my words"}).json()
    assert r["verified"] == 1 and r["verified_by"] == "Adv. Test" and r["holding"] == "my words" and r["verified_at"]
    hit = c.get("/api/research/search", params={"q": "section 37 custody"}).json()["results"][0]
    assert hit["verified"] == 1 and hit["verified_by"] == "Adv. Test" and hit["holding"] == "my words"
    r = c.post("/api/research/verify", json={"id": "a", "verified": False}).json()
    assert r["verified"] == 0 and r["verified_by"] is None and r["holding"] == "my words"


def test_verify_needs_name_and_known_id():
    assert c.post("/api/research/verify", json={"id": "a", "verified": True}).status_code == 422
    assert c.post("/api/research/verify", json={"id": "zz", "verified": False}).status_code == 404


def test_reingest_keeps_verification():
    c.post("/api/research/verify", json={"id": "a", "verified": True, "advocate": "Adv. Test"})
    con = connect()
    ingest_text(con, id="a", name="Alpha v. State", text="1. Changed text.\n")
    r = con.execute("SELECT verified, verified_by FROM judgments WHERE id='a'").fetchone()
    con.close()
    assert (r["verified"], r["verified_by"]) == (1, "Adv. Test")
