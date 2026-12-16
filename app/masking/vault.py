"""Per-case vault: token <-> real values. Encrypted with Fernet, key from argon2id of a password."""
import base64
import json
import os
import re
from pathlib import Path

from argon2.low_level import Type, hash_secret_raw
from cryptography.fernet import Fernet, InvalidToken

_MAGIC = b"BAILVAULT1"


class WrongPassword(Exception):
    pass


NAME_KINDS = {"ACCUSED", "VICTIM", "COMPLAINANT", "WITNESS", "PERSON"}


def normalize(kind: str, value: str) -> str:
    v = value.strip()
    if kind in NAME_KINDS:
        v = re.sub(r"\b(?:mr|mrs|ms|smt|sri|shri|dr|late)\b\.?", "", v, flags=re.I)
        return re.sub(r"\s+", " ", v.replace(".", " ")).strip().lower()
    if kind == "EMAIL":
        return v.lower()
    if kind in {"PHONE", "AADHAAR", "ACCOUNT", "PINCODE"}:
        d = re.sub(r"\D", "", v)
        return d[-10:] if kind == "PHONE" and len(d) > 10 else d
    if kind in {"PAN", "IFSC", "GSTIN", "VEHICLE", "VOTER", "PASSPORT"}:
        return re.sub(r"[\s-]", "", v).upper()
    return re.sub(r"\s+", " ", v).lower()


def _key(password: str, salt: bytes) -> bytes:
    raw = hash_secret_raw(
        password.encode(), salt, time_cost=3, memory_cost=65536, parallelism=2, hash_len=32, type=Type.ID
    )
    return base64.urlsafe_b64encode(raw)


class Vault:
    def __init__(self):
        self.tokens: dict[str, dict] = {}  # token -> {"kind", "norm", "variants": [..]}
        self._index: dict[tuple[str, str], str] = {}
        self._count: dict[str, int] = {}

    def token_for(self, kind: str, value: str) -> str:
        norm = normalize(kind, value)
        key = (kind, norm)
        if kind in NAME_KINDS:  # one person, one token: keep the first role
            for k in NAME_KINDS:
                if (k, norm) in self._index:
                    key = (k, norm)
                    break
        if key not in self._index:
            n = self._count.get(kind, 0) + 1
            self._count[kind] = n
            tok = f"[{kind}_{n}]"
            self._index[key] = tok
            self.tokens[tok] = {"kind": kind, "norm": norm, "variants": []}
        tok = self._index[key]
        self.add_variant(tok, value)
        return tok

    def add_variant(self, token: str, value: str) -> None:
        e = self.tokens[token]
        if value not in e["variants"]:
            e["variants"].append(value)
        self._index.setdefault((e["kind"], normalize(e["kind"], value)), token)

    def variants(self) -> list[tuple[str, str]]:
        """(variant, token) pairs, longest first."""
        out = [(v, t) for t, e in self.tokens.items() for v in e["variants"]]
        return sorted(out, key=lambda p: -len(p[0]))

    def real_values(self) -> list[str]:
        return [v for v, _ in self.variants()]

    def to_json(self) -> bytes:
        return json.dumps(self.tokens, ensure_ascii=False).encode()

    @classmethod
    def from_json(cls, data: bytes) -> "Vault":
        v = cls()
        v.tokens = json.loads(data)
        for tok, e in v.tokens.items():
            v._index[(e["kind"], e["norm"])] = tok
            for var in e["variants"]:
                v._index.setdefault((e["kind"], normalize(e["kind"], var)), tok)
            v._count[e["kind"]] = max(v._count.get(e["kind"], 0), int(tok.strip("[]").rsplit("_", 1)[1]))
        return v

    def save(self, path: str | Path, password: str) -> None:
        salt = os.urandom(16)
        blob = Fernet(_key(password, salt)).encrypt(self.to_json())
        Path(path).write_bytes(_MAGIC + salt + blob)

    @classmethod
    def load(cls, path: str | Path, password: str) -> "Vault":
        raw = Path(path).read_bytes()
        if not raw.startswith(_MAGIC):
            raise ValueError("not a vault file")
        salt, blob = raw[len(_MAGIC):len(_MAGIC) + 16], raw[len(_MAGIC) + 16:]
        try:
            return cls.from_json(Fernet(_key(password, salt)).decrypt(blob))
        except InvalidToken:
            raise WrongPassword("wrong password or corrupt vault")


_CASE_MAGIC = b"BAILCASE1"


def encrypt_blob(data: bytes, password: str) -> bytes:
    salt = os.urandom(16)
    return _CASE_MAGIC + salt + Fernet(_key(password, salt)).encrypt(data)


def decrypt_blob(raw: bytes, password: str) -> bytes:
    if not raw.startswith(_CASE_MAGIC):
        raise ValueError("not a case file")
    salt, blob = raw[len(_CASE_MAGIC):len(_CASE_MAGIC) + 16], raw[len(_CASE_MAGIC) + 16:]
    try:
        return Fernet(_key(password, salt)).decrypt(blob)
    except InvalidToken:
        raise WrongPassword("wrong password or corrupt case file")
