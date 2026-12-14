"""All data is fake."""
import pytest
from fastapi.testclient import TestClient

from app import config
from app.api import app

c = TestClient(app)
TEXT = "Raju Kumar S/o Venkat Rao, R/o H.No 1-2-3, Miyapur Colony, Hyderabad, aged 30. Phone 9876543210. Raju Kumar denies."


@pytest.fixture(autouse=True)
def cases(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CASES_DIR", tmp_path)
    return tmp_path


def items_from_detect(text):
    hits = c.post("/api/mask/detect", json={"text": text}).json()["hits"]
    return [{"kind": h["kind"], "value": h["text"], "alias_of": h["alias_of"]} for h in hits], hits


def test_detect_offsets_slice_text():
    _, hits = items_from_detect(TEXT)
    assert hits and all(TEXT[h["start"]:h["end"]] == h["text"] for h in hits)


def test_detect_offsets_utf16():
    t = "😀 Raju Kumar"
    hits = c.post("/api/mask/detect", json={"text": t}).json()["hits"]
    h = hits[0]
    u16 = t.encode("utf-16-le")
    assert u16[h["start"] * 2:h["end"] * 2].decode("utf-16-le") == "Raju Kumar"


def test_apply_unmask_roundtrip(cases):
    items, _ = items_from_detect(TEXT)
    r = c.post("/api/mask/apply", json={"text": TEXT, "items": items, "case_id": "CR-1-2026", "password": "pw"}).json()
    assert r["leak"]["ok"]
    for secret in ["Raju", "Venkat", "9876543210", "Miyapur"]:
        assert secret not in r["masked"]
    assert (cases / "CR-1-2026" / "vault.enc").exists()
    assert b"Raju" not in (cases / "CR-1-2026" / "vault.enc").read_bytes()
    back = c.post("/api/mask/unmask", json={"text": r["masked"], "case_id": "CR-1-2026", "password": "pw"}).json()
    assert "Raju Kumar" in back["text"] and "9876543210" in back["text"]


def test_rejected_hit_stays_unmasked():
    items, _ = items_from_detect(TEXT)
    items = [i for i in items if i["value"] != "Venkat Rao"]
    r = c.post("/api/mask/apply", json={"text": TEXT, "items": items, "case_id": "X1", "password": "pw"}).json()
    assert "Venkat Rao" in r["masked"]
    assert not r["leak"]["ok"]  # leak check still warns: a name is left


def test_manual_missed_word():
    r = c.post(
        "/api/mask/apply",
        json={"text": "Seen with Zorro Blake. Zorro Blake ran.", "items": [{"kind": "PERSON", "value": "Zorro Blake"}],
              "case_id": "X2", "password": "pw"},
    ).json()
    assert "Zorro" not in r["masked"] and r["masked"].count("[PERSON_1]") == 2


def test_second_apply_reuses_vault_tokens():
    a = {"text": "Raju Kumar here", "items": [{"kind": "ACCUSED", "value": "Raju Kumar"}], "case_id": "X3", "password": "pw"}
    c.post("/api/mask/apply", json=a)
    b = c.post("/api/mask/apply", json={**a, "text": "Later: Raju Kumar again"}).json()
    assert b["masked"] == "Later: [ACCUSED_1] again"


def test_wrong_password_and_missing_vault():
    a = {"text": "x", "items": [], "case_id": "X4", "password": "pw"}
    c.post("/api/mask/apply", json=a)
    assert c.post("/api/mask/apply", json={**a, "password": "bad"}).status_code == 403
    assert c.post("/api/mask/unmask", json={"text": "x", "case_id": "X4", "password": "bad"}).status_code == 403
    assert c.post("/api/mask/unmask", json={"text": "x", "case_id": "nope", "password": "pw"}).status_code == 404


def test_bad_case_id_and_kind():
    base = {"text": "x", "items": [], "password": "pw"}
    assert c.post("/api/mask/apply", json={**base, "case_id": "../evil"}).status_code == 422
    bad = {**base, "case_id": "ok", "items": [{"kind": "NOPE", "value": "x"}]}
    assert c.post("/api/mask/apply", json=bad).status_code == 422
