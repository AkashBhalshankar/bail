import io

import pytest
from docx import Document
from fastapi.testclient import TestClient

from app import config
from app.api import app
from app.research.db import connect
from app.research.ingest import ingest_text

c = TestClient(app)
BODY = {
    "facts": {"petitioner_name": "Raju Kumar", "age": 30, "occupation": "driver", "address": "Hyderabad",
              "police_station": "Miyapur", "crime_no": "1", "crime_year": "2026", "sections": "20(b) NDPS",
              "arrest_date": "2026-11-01", "substance": "ganja", "grams": 25000, "chargesheet_filed": True},
    "authority_ids": ["a"],
    "today": "2026-12-14",
}


@pytest.fixture(autouse=True)
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    con = connect()
    ingest_text(con, id="a", name="Mohd. Test v. State", citation="(2023) 18 SCC 166", side="accused",
                text="1. Intro.\n2. Prolonged incarceration violates Article 21 despite section 37 NDPS.\n")
    con.execute("UPDATE judgments SET holding='s.37 and prolonged custody' WHERE id='a'")
    con.close()


def test_generate_and_docx():
    d = c.post("/api/draft/generate", json=BODY).json()
    assert d["route"]["bnss"] == "s.483" and d["guard"]["ok"] and "[1]" in d["text"]
    for part in ("petition", "note"):
        r = c.post("/api/draft/docx", json={"part": part, "draft": d})
        assert r.status_code == 200 and r.headers["content-type"].startswith("application/vnd.openxmlformats")
        doc = Document(io.BytesIO(r.content))
        text = "\n".join(p.text for p in doc.paragraphs) + "\n".join(x.text for t in doc.tables for row in t.rows for x in row.cells)
        assert "Raju Kumar" in text or part == "note"
        assert "Mohd. Test v. State" in text


def test_check_endpoint():
    r = c.post("/api/draft/check", json={"text": "See Ram Prakash v. State of Mars (2031) 9 SCC 999."}).json()
    assert not r["ok"] and {i["kind"] for i in r["issues"]} >= {"unknown_citation"}


def test_bad_part_rejected():
    assert c.post("/api/draft/docx", json={"part": "x", "draft": {}}).status_code == 422


def test_docx_unmasks_from_vault(tmp_path, monkeypatch):
    import io

    from docx import Document

    from app import config
    monkeypatch.setattr(config, "CASES_DIR", tmp_path)
    text = "Accused Raju Kumar S/o Venkat Rao, aged 30. Raju Kumar denies."
    hits = c.post("/api/mask/detect", json={"text": text}).json()["hits"]
    items = [{"kind": h["kind"], "value": h["text"], "alias_of": h["alias_of"]} for h in hits]
    masked = c.post("/api/mask/apply", json={"text": text, "items": items, "case_id": "D-1", "password": "pw"}).json()["masked"]
    draft = {"petition": [{"kind": "para", "text": masked + " Accused 1 stays. Ref [1] [[PLACE]] [ACCUSED_9]."}], "authorities": []}

    def docx_text(**extra):
        r = c.post("/api/draft/docx", json={"part": "petition", "draft": draft, **extra})
        return r, "\n".join(p.text for p in Document(io.BytesIO(r.content)).paragraphs) if r.status_code == 200 else ""

    r, plain = docx_text()
    assert "Raju Kumar" not in plain and "[ACCUSED_1]" in plain
    r, plain = docx_text(case_id="D-1", password="pw")
    assert "Raju Kumar" in plain and "Venkat Rao" in plain and "[ACCUSED_1]" not in plain
    assert "Accused 1 stays" in plain and "[[PLACE]]" in plain
    assert r.headers["x-unknown-tokens"] == "[ACCUSED_9]"
    assert docx_text(case_id="D-1", password="bad")[0].status_code == 403
    assert docx_text(case_id="NOPE", password="pw")[0].status_code == 404
    assert docx_text(case_id="D-1")[0].status_code == 422
