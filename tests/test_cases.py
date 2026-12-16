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


def test_charge_sheet_status_respects_negation():
    not_filed = extract_facts("No charge sheet had been filed as of 15-12-2026.")
    filed = extract_facts("The final report was filed before the court.")
    assert not_filed["chargesheet_filed"]["value"] is False
    assert filed["chargesheet_filed"]["value"] is True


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


def test_case_encrypted_and_password_gated(cases):
    r = c.post("/api/cases", json={"id": "CASE-1", "title": "CR-123-2026", "password": "pw"})
    assert r.status_code == 200
    assert c.post("/api/cases", json={"id": "CASE-1", "password": "pw"}).status_code == 409
    assert c.post("/api/cases", json={"id": "../x", "password": "pw"}).status_code == 422
    secret = "crime 123/2024 seized ganja"
    r = c.put("/api/cases/CASE-1", json={"password": "pw", "masked_text": secret, "facts": {"grams": 25500}})
    assert r.json()["facts"]["grams"] == 25500
    raw = (cases / "CASE-1" / "case.enc").read_bytes()
    assert b"ganja" not in raw and b"CR-123" not in raw and not (cases / "CASE-1" / "case.json").exists()
    assert c.post("/api/cases/CASE-1/open", json={"password": "pw"}).json()["masked_text"] == secret
    assert c.post("/api/cases/CASE-1/open", json={"password": "bad"}).status_code == 403
    assert c.put("/api/cases/CASE-1", json={"password": "bad", "masked_text": "x"}).status_code == 403
    assert c.post("/api/cases/NOPE/open", json={"password": "pw"}).status_code == 404
    listing = c.get("/api/cases").json()
    assert [x["id"] for x in listing] == ["CASE-1"] and "title" not in listing[0]


def test_title_with_name_rejected():
    r = c.post("/api/cases", json={"id": "C2", "title": "Accused Raju Kumar bail", "password": "pw"})
    assert r.status_code == 422 and "code" in r.json()["detail"]
    r = c.post("/api/cases", json={"id": "C3", "title": "phone 9876543210", "password": "pw"})
    assert r.status_code == 422
    assert c.post("/api/cases", json={"id": "C4", "title": "CR-45-2024 NDPS", "password": "pw"}).status_code == 200


def test_delete_case_wipes_folder(cases):
    c.post("/api/cases", json={"id": "D1", "password": "pw"})
    (cases / "D1" / "vault.enc").write_bytes(b"x" * 50)
    assert c.request("DELETE", "/api/cases/D1", json={"password": "bad"}).status_code == 403
    assert (cases / "D1").exists()
    assert c.request("DELETE", "/api/cases/D1", json={"password": "pw"}).json() == {"deleted": "D1"}
    assert not (cases / "D1").exists()
    assert c.request("DELETE", "/api/cases/D1", json={"password": "pw"}).status_code == 404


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
