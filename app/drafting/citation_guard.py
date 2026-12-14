"""Citation guard: nothing in a draft may cite a case, citation or quote that is not in the local library."""
import re
import sqlite3
import unicodedata
from dataclasses import dataclass, field

_CITE = [
    re.compile(r"\(\d{4}\)\s*\d+\s*SCC\s*\d+"),
    re.compile(r"\d{4}\s+SCC\s+OnLine\s+\w+\s+\d+"),
    re.compile(r"\[\d{4}\]\s*\d+\s*S\.?C\.?R\.?\s*\d+"),
]
_REF = re.compile(r"\[(P?\d{1,3})\]|\[Ref-(\d{1,3})\]")
_QUOTE = re.compile(r"[“\"]([^”\"]{20,})[”\"]")
_VS = re.compile(r"((?:[A-Za-z.@&'()\-]+ ){1,3}[A-Za-z.@&'()\-]+) (?:v\.|vs\.|versus) ((?:[A-Za-z.@&'()\-]+ ?){1,4})")
_STOP = {"v", "vs", "versus", "state", "of", "the", "and", "anr", "ors", "others", "another", "etc", "union", "india", "by", "rep"}


def norm_cite(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def norm_text(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _tokens(s: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", s.lower()) if t not in _STOP and len(t) > 1]


@dataclass
class Issue:
    kind: str  # unknown_citation | unknown_case | bad_quote | bad_ref
    text: str
    detail: str = ""


@dataclass
class GuardReport:
    issues: list[Issue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.issues


def check_draft(con: sqlite3.Connection, text: str, *, n_refs: int = 0, n_prosecution_refs: int = 0,
                allowed_ids: list[str] | None = None) -> GuardReport:
    rep = GuardReport()
    rows = con.execute("SELECT id, name, citation, citation_alt FROM judgments").fetchall()
    known_cites = {norm_cite(c) for r in rows for c in (r["citation"], r["citation_alt"]) if c}
    name_tokens = [set(_tokens(r["name"])) for r in rows]

    for rx in _CITE:
        for m in rx.finditer(text):
            if norm_cite(m.group()) not in known_cites:
                rep.issues.append(Issue("unknown_citation", m.group(), "not in the local library"))

    for m in _VS.finditer(text):
        left, right = _tokens(m.group(1))[-2:], _tokens(m.group(2))[:2]
        want = set(left + right)
        if want and not any(want <= toks for toks in name_tokens):
            rep.issues.append(Issue("unknown_case", m.group(0).strip(), "no such case in the local library"))

    for m in _REF.finditer(text):
        ref = m.group(1) or m.group(2)
        n, pros = int(ref.lstrip("P")), ref.startswith("P")
        if n < 1 or n > (n_prosecution_refs if pros else n_refs):
            rep.issues.append(Issue("bad_ref", m.group(0), "reference has no matching authority"))

    pool = (
        [r["text"] for i in allowed_ids for r in con.execute("SELECT text FROM paragraphs WHERE judgment_id=?", (i,))]
        if allowed_ids is not None
        else None
    )
    normed = [norm_text(p) for p in pool] if pool is not None else None
    for m in _QUOTE.finditer(text):
        q = norm_text(m.group(1))
        if len(q.split()) < 5:
            continue
        if normed is not None:
            found = any(q in p for p in normed)
        else:
            found = bool(con.execute("SELECT 1 FROM para_fts WHERE para_fts MATCH ? LIMIT 1", (f'"{q}"',)).fetchone())
        if not found:
            rep.issues.append(Issue("bad_quote", m.group(1)[:80], "quoted words not found in the stored judgment"))
    return rep
