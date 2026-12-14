"""All data is fake."""
import io

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app import config
from app.api import app
from app.docs.extract_text import extract_text
from app.facts.extract import extract_facts

c = TestClient(app)
FIR = ("FIR Cr.No. 123/2024 of [PLACE_1] P.S. Offence u/s 8(c) r/w 20(b)(ii)(C) of NDPS Act, 1985. "
       "[ACCUSED_1] S/o [PERSON_1], aged 30 years, Occ: Driver. Police seized 25.5 Kgs of dry ganja from the "
       "vehicle. The accused was arrested on 12-03-2024 at 10 PM.")


@pytest.fixture(autouse=True)
def cases(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CASES_DIR", tmp_path)
    return tmp_path


def pdf_bytes(text):
    d = pymupdf.open()
    d.new_page().insert_text((50, 80), text)
    return d.tobytes()


def test_facts_from_fir():
    f = extract_facts(FIR)
    assert f["crime_no"]["value"] == "123" and f["crime_year"]["value"] == "2024"
    assert f["ndps_sections"]["value"] == ["8", "20"]
    assert f["substance"]["value"] == "ganja" and f["grams"]["value"] == 25500.0
    assert f["arrest_date"]["value"] == "2024-03-12"
    assert f["age"]["value"] == 30 and f["occupation"]["value"] == "Driver"
    assert f["police_station"]["value"] == "[PLACE_1]"


def test_facts_missing_fields_absent():
    assert extract_facts("Nothing useful here.") == {}


def test_several_quantities_noted():
    f = extract_facts("Ganja 2 Kgs was seized, later total ganja 5 kgs found.")
    assert f["grams"]["value"] == 5000.0 and "note" in f["grams"]


def test_text_pdf():
    ex = extract_text("fir.pdf", pdf_bytes("Cr.No. 7/2023 u/s 20(b) NDPS Act seized ganja from the accused"))
    assert ex.method == "text" and "Cr.No. 7/2023" in ex.text


def test_upload_endpoint_txt_and_bad_type():
    r = c.post("/api/docs/extract", files={"file": ("a.txt", FIR.encode(), "text/plain")})
    assert r.status_code == 200 and "Cr.No. 123/2024" in r.json()["text"]
    assert c.post("/api/docs/extract", files={"file": ("a.exe", b"x", "application/octet-stream")}).status_code == 415


def test_facts_endpoint():
    r = c.post("/api/facts/extract", json={"text": FIR})
    assert r.json()["facts"]["substance"]["value"] == "ganja"


def test_case_crud(cases):
    assert c.post("/api/cases", json={"id": "CASE-1", "title": "code A"}).status_code == 200
    assert c.post("/api/cases", json={"id": "CASE-1"}).status_code == 409
    assert c.post("/api/cases", json={"id": "../x"}).status_code == 422
    r = c.put("/api/cases/CASE-1", json={"masked_text": FIR, "facts": {"grams": 25500}})
    assert r.json()["facts"]["grams"] == 25500
    assert c.get("/api/cases/CASE-1").json()["masked_text"] == FIR
    assert [x["id"] for x in c.get("/api/cases").json()] == ["CASE-1"]
    assert c.get("/api/cases/NOPE").status_code == 404


def test_scanned_pdf_uses_ocr():
    from app.docs.extract_text import ocr_available
    if not ocr_available():
        pytest.skip("OCR not installed")
    d = pymupdf.open()
    page = d.new_page()
    page.insert_text((60, 120), "Cr.No. 77/2023 u/s 20(b) NDPS Act, ganja 3 Kgs seized", fontsize=22)
    img = page.get_pixmap(dpi=150).tobytes("png")
    scan = pymupdf.open()
    scan.new_page().insert_image(scan[0].rect, stream=img)
    ex = extract_text("scan.pdf", scan.tobytes())
    assert ex.method == "ocr" and "77/2023" in ex.text.replace(" ", "")


def test_fir_header_not_overmasked():
    from app.masking.detectors.combined import detect_all
    t = "Cr.No. 45/2024 of Miyapur P.S. Offence u/s 20(b) NDPS Act. Occ: Driver, aged 30."
    assert [t[s.start:s.end] for s in detect_all(t)] == ["Miyapur"]


def test_ocr_engine_env(monkeypatch):
    from app.docs import extract_text as et
    monkeypatch.setenv("BAIL_OCR", "rapidocr")
    assert et.ocr_engine() in ("rapidocr", "")
    monkeypatch.setenv("BAIL_OCR", "nothing")
    assert et.ocr_engine() == ""


def test_telugu_scan_needs_ocria():
    import os

    from PIL import Image, ImageDraw, ImageFont

    from app.docs import extract_text as et
    font = "C:/Windows/Fonts/Nirmala.ttf"
    if et.ocr_engine() != "ocria" or not os.path.exists(font):
        pytest.skip("needs OCRia models and a Telugu font")
    im = Image.new("RGB", (1300, 200), "white")
    ImageDraw.Draw(im).text((40, 60), "నిందితుడు రాజు కుమార్ డ్రైవర్ హైదరాబాద్", font=ImageFont.truetype(font, 40), fill="black")
    buf = io.BytesIO()
    im.save(buf, "PNG")
    ex = extract_text("t.png", buf.getvalue())
    assert ex.engine == "ocria" and sum("\u0c00" <= ch <= "\u0c7f" for ch in ex.text) > 15
