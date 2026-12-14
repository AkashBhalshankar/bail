"""Mask / review / unmask endpoints. Vault lives in cases/<case_id>/vault.enc, encrypted."""
import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import config
from app.masking import masker
from app.masking.detectors.combined import detect_all
from app.masking.leak_check import leak_check
from app.masking.unmasker import unmask
from app.masking.vault import Vault, WrongPassword

router = APIRouter(prefix="/api/mask")

KINDS = {
    "ACCUSED", "VICTIM", "COMPLAINANT", "WITNESS", "PERSON", "ADDRESS", "PLACE", "PHONE", "EMAIL", "AADHAAR",
    "PAN", "IFSC", "GSTIN", "VEHICLE", "VOTER", "PASSPORT", "ACCOUNT", "PINCODE", "DOB",
}
_CASE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _u16(text: str, i: int) -> int:
    """Code-point index to UTF-16 index, so the browser can slice the same text."""
    return len(text[:i].encode("utf-16-le")) // 2


class DetectIn(BaseModel):
    text: str


class Item(BaseModel):
    kind: str
    value: str = Field(min_length=1)
    alias_of: str | None = None


class ApplyIn(BaseModel):
    text: str
    items: list[Item]
    case_id: str
    password: str = Field(min_length=1)


class UnmaskIn(BaseModel):
    text: str
    case_id: str
    password: str = Field(min_length=1)


def _vault_path(case_id: str):
    if not _CASE_ID.match(case_id):
        raise HTTPException(422, "case_id: letters, digits, - and _ only")
    return config.CASES_DIR / case_id / "vault.enc"


@router.post("/detect")
def detect(body: DetectIn):
    hits = []
    for i, sp in enumerate(detect_all(body.text)):
        hits.append(
            {
                "id": i,
                "start": _u16(body.text, sp.start),
                "end": _u16(body.text, sp.end),
                "kind": sp.kind,
                "text": sp.text(body.text),
                "alias_of": sp.alias_of,
            }
        )
    return {"hits": hits}


@router.post("/apply")
def apply(body: ApplyIn):
    path = _vault_path(body.case_id)
    for it in body.items:
        if it.kind not in KINDS:
            raise HTTPException(422, f"unknown kind: {it.kind}")
    try:
        vault = Vault.load(path, body.password) if path.exists() else Vault()
    except WrongPassword:
        raise HTTPException(403, "wrong password")
    res = masker.mask_items(body.text, vault, [(i.kind, i.value, i.alias_of) for i in body.items])
    path.parent.mkdir(parents=True, exist_ok=True)
    vault.save(path, body.password)
    rep = leak_check(res.text, vault)
    tokens = [
        {"token": t, "kind": e["kind"], "count": res.text.count(t)}
        for t, e in vault.tokens.items()
        if res.text.count(t)
    ]
    return {
        "masked": res.text,
        "tokens": tokens,
        "leak": {
            "ok": rep.ok,
            "leaked_values": rep.leaked_values,
            "leftover_patterns": [{"kind": k, "text": t} for k, t in rep.leftover_patterns],
        },
    }


@router.post("/unmask")
def unmask_text(body: UnmaskIn):
    path = _vault_path(body.case_id)
    if not path.exists():
        raise HTTPException(404, "no vault for this case")
    try:
        vault = Vault.load(path, body.password)
    except WrongPassword:
        raise HTTPException(403, "wrong password")
    r = unmask(body.text, vault)
    return {"text": r.text, "unknown_tokens": r.unknown_tokens}
