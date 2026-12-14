"""Case workspace. cases/<id>/case.json holds only MASKED text and facts. Real values live in vault.enc."""
import json
import re
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app import config
from app.docs.extract_text import extract_text, ocr_available, ocr_engine
from app.facts.extract import extract_facts

router = APIRouter(prefix="/api")
_CASE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
MAX_UPLOAD = 30 * 1024 * 1024


def _dir(case_id: str):
    if not _CASE_ID.fullmatch(case_id):
        raise HTTPException(422, "bad case id")
    return config.CASES_DIR / case_id


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read(case_id: str) -> dict:
    f = _dir(case_id) / "case.json"
    if not f.exists():
        raise HTTPException(404, "no such case")
    return json.loads(f.read_text(encoding="utf-8"))


def _write(case_id: str, data: dict) -> None:
    d = _dir(case_id)
    d.mkdir(parents=True, exist_ok=True)
    data["updated"] = _now()
    (d / "case.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


@router.post("/docs/extract")
async def docs_extract(file: UploadFile):
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "file over 30 MB")
    try:
        ex = extract_text(file.filename or "", data)
    except ValueError as e:
        raise HTTPException(415, str(e))
    except Exception:
        raise HTTPException(422, "could not read this file")
    return {"text": ex.text, "method": ex.method, "pages": ex.pages, "warnings": ex.warnings, "engine": ex.engine,
            "chars": len(ex.text)}


@router.get("/docs/ocr")
def ocr_status():
    return {"available": ocr_available(), "engine": ocr_engine()}


class TextIn(BaseModel):
    text: str


@router.post("/facts/extract")
def facts_extract(body: TextIn):
    return {"facts": extract_facts(body.text)}


class CaseIn(BaseModel):
    id: str
    title: str = Field(default="", max_length=120)


class CaseSave(BaseModel):
    title: str | None = Field(default=None, max_length=120)
    masked_text: str | None = None
    facts: dict | None = None
    docs: list[dict] | None = None


@router.get("/cases")
def list_cases():
    out = []
    if config.CASES_DIR.exists():
        for f in config.CASES_DIR.glob("*/case.json"):
            try:
                c = json.loads(f.read_text(encoding="utf-8"))
            except ValueError:
                continue
            out.append({"id": f.parent.name, "title": c.get("title", ""), "updated": c.get("updated", "")})
    return sorted(out, key=lambda c: c["updated"], reverse=True)


@router.post("/cases")
def create_case(body: CaseIn):
    if (_dir(body.id) / "case.json").exists():
        raise HTTPException(409, "case id already exists")
    c = {"title": body.title, "created": _now(), "masked_text": "", "facts": {}, "docs": []}
    _write(body.id, c)
    return {"id": body.id, **c}


@router.get("/cases/{case_id}")
def get_case(case_id: str):
    return {"id": case_id, **_read(case_id)}


@router.put("/cases/{case_id}")
def save_case(case_id: str, body: CaseSave):
    c = _read(case_id)
    for k, v in body.model_dump(exclude_none=True).items():
        c[k] = v
    _write(case_id, c)
    return {"id": case_id, **c}
