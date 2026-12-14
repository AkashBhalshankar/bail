from fastapi.testclient import TestClient

from app.api import app

c = TestClient(app)


def post(body, today="2026-03-01"):
    return c.post("/api/bail/route", params={"today": today}, json=body)


def test_health():
    assert c.get("/api/health").json() == {"ok": True}


def test_substances():
    assert c.get("/api/substances").json()["ganja"] == {"small": 1000, "commercial": 20000}


def test_ganja_3kg():
    r = post({"substance": "ganja", "grams": 3000, "arrest_date": "2026-01-01"}).json()
    assert r["category"] == "intermediate"
    assert r["s37"] is False
    assert r["default_bail_limit_days"] == 60


def test_ganja_25kg():
    r = post({"substance": "ganja", "grams": 25000, "arrest_date": "2026-01-01"}).json()
    assert r["category"] == "commercial"
    assert r["s37"] is True
    assert r["default_bail_limit_days"] == 180
    assert r["route"] == "regular_court"
    assert r["default_bail_days_left"] == 121


def test_default_bail_route():
    r = post({"substance": "ganja", "grams": 3000, "arrest_date": "2026-01-01"}, today="2026-03-10").json()
    assert r["bnss"] == "s.187(3)"


def test_anticipatory():
    assert post({"arrested": False}).json()["bnss"] == "s.482"


def test_bad_input():
    assert post({"substance": "sugar", "grams": 5}).status_code == 422
    assert post({"substance": "ganja"}).status_code == 422
