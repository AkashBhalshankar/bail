"""Case workspace. cases/<id>/case.enc holds MASKED text, facts and audit metadata, encrypted with the vault password.
Real values live in vault.enc. Nothing readable is stored beside them."""
import json
import re
import shutil
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app import config
from app.docs.extract_text import extract_text, ocr_available, ocr_engine
from app.facts.extract import extract_facts
from app.masking.detectors.combined import detect_all
from app.masking.vault import WrongPassword, decrypt_blob, encrypt_blob

router = APIRouter(prefix="/api")
_CASE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
MAX_UPLOAD = 30 * 1024 * 1024
_PII_IN_TITLE = {"ACCUSED", "VICTIM", "COMPLAINANT", "WITNESS", "PERSON", "PHONE", "EMAIL", "AADHAAR", "PAN"}


def _dir(case_id: str):
    if not _CASE_ID.fullmatch(case_id):
        raise HTTPException(422, "bad case id")
    return config.CASES_DIR / case_id


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _check_title(title: str) -> None:
    if any(sp.kind in _PII_IN_TITLE for sp in detect_all(title)):
        raise HTTPException(422, "The title looks like it has a name or ID. Use a code, such as CR-123-2026.")


def _read(case_id: str, password: str) -> dict:
    f = _dir(case_id) / "case.enc"
    if not f.exists():
        raise HTTPException(404, "no such case")
    try:
        return json.loads(decrypt_blob(f.read_bytes(), password))
    except WrongPassword:
        raise HTTPException(403, "wrong password")


def _write(case_id: str, data: dict, password: str) -> None:
    d = _dir(case_id)
    d.mkdir(parents=True, exist_ok=True)
    data["updated"] = _now()
    (d / "case.enc").write_bytes(encrypt_blob(json.dumps(data, ensure_ascii=False).encode(), password))


def append_case_audit(case_id: str, password: str, event: dict) -> bool:
    """Append a metadata-only audit event inside the encrypted case file, if it exists."""
    try:
        data = _read(case_id, password)
    except HTTPException:
        return False
    events = data.get("audit")
    if not isinstance(events, list):
        events = []
    events.append(event)
    data["audit"] = events[-100:]
    _write(case_id, data, password)
    return True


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
    password: str = Field(min_length=1)


class Open(BaseModel):
    password: str = Field(min_length=1)


class CaseSave(BaseModel):
    password: str = Field(min_length=1)
    title: str | None = Field(default=None, max_length=120)
    masked_text: str | None = None
    facts: dict | None = None
    petition_form: dict | None = None


@router.get("/cases")
def list_cases():
    """Ids only. Titles and contents are inside the encrypted file."""
    if not config.CASES_DIR.exists():
        return []
    items = [{"id": f.parent.name, "updated": datetime.fromtimestamp(f.stat().st_mtime, timezone.utc).isoformat(timespec="seconds")}
             for f in config.CASES_DIR.glob("*/case.enc")]
    return sorted(items, key=lambda c: c["updated"], reverse=True)


@router.post("/cases")
def create_case(body: CaseIn):
    _check_title(body.title)
    _check_title(body.id.replace("-", " ").replace("_", " "))
    if (_dir(body.id) / "case.enc").exists():
        raise HTTPException(409, "case id already exists")
    c = {"title": body.title, "created": _now(), "masked_text": "", "facts": {}}
    _write(body.id, c, body.password)
    return {"id": body.id, **c}


@router.post("/cases/{case_id}/open")
def open_case(case_id: str, body: Open):
    return {"id": case_id, **_read(case_id, body.password)}


@router.put("/cases/{case_id}")
def save_case(case_id: str, body: CaseSave):
    c = _read(case_id, body.password)
    if body.title is not None:
        _check_title(body.title)
    for k, v in body.model_dump(exclude_none=True, exclude={"password"}).items():
        c[k] = v
    _write(case_id, c, body.password)
    return {"id": case_id, **c}


def _wipe(path) -> None:
    """Overwrite then delete. Best effort: SSD wear levelling and backups may keep copies."""
    for f in path.rglob("*"):
        if f.is_file():
            try:
                n = f.stat().st_size
                with open(f, "r+b") as fh:
                    fh.write(b"\0" * n)
                    fh.flush()
            except OSError:
                pass
    shutil.rmtree(path, ignore_errors=True)


@router.delete("/cases/{case_id}")
def delete_case(case_id: str, body: Open):
    d = _dir(case_id)
    if not d.exists():
        raise HTTPException(404, "no such case")
    _read(case_id, body.password)  # password must be right
    _wipe(d)
    return {"deleted": case_id}
