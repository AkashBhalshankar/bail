"""Judgment text -> numbered paragraphs, issue tags, side guess -> SQLite."""
import hashlib
import re
import sqlite3
from datetime import datetime

# Issue tags by keyword rules. Cheap and explainable. Advocate can correct later.
TAG_RULES = {
    "ndps": r"narcotic drugs and psychotropic|\bN\.?D\.?P\.?S\.?\b",
    "s37": r"section\s+37\b|\bs\.\s?37\b|twin conditions|reasonable grounds for believing",
    "s67": r"section\s+67\b.{0,60}(?:ndps|narcotic)|(?:ndps|narcotic).{0,60}section\s+67\b|tofan singh",
    "prolonged": r"prolonged (?:incarceration|custody|detention)|long (?:period of )?(?:incarceration|custody)"
                 r"|period of (?:incarceration|custody)|(?:years|months) in (?:jail|custody)|speedy trial",
    "art21": r"article\s+21\b",
    "default": r"default bail|statutory bail|section\s+167\s?\(2\)|section\s+187\s?\(3\)|\b167\(2\)",
    "anticipatory": r"anticipatory bail|section\s+438\b|section\s+482\s+(?:of the )?(?:bnss|bharatiya nagarik)",
    "bail": r"\bbail\b",
}
_TAG_RX = {t: re.compile(p, re.I | re.S) for t, p in TAG_RULES.items()}


def tag_text(text: str) -> list[str]:
    tags = []
    for t, rx in _TAG_RX.items():
        n = len(rx.findall(text))
        if n >= (3 if t == "bail" else 1):
            tags.append(t)
    if "ndps" not in tags:  # "section 37" and "section 67" exist in other Acts (PMLA, Evidence Act ...)
        tags = [t for t in tags if t not in {"s37", "s67"}]
    return tags


def split_paragraphs(text: str) -> list[tuple[int, str]]:
    """Split on judgment paragraph numbers (1., 2., 3. ...). Accept only the next expected number,
    so lists and dates inside a paragraph do not split it. Para 0 = header."""
    text = text.replace("\r", "")
    marks = []
    expect = 1
    for m in re.finditer(r"(?m)^[ \t]*(\d{1,3})\s*\.[ \t]+(?=\S)", text):
        if int(m.group(1)) == expect:
            marks.append((expect, m.start(), m.end()))
            expect += 1
    if not marks:  # no numbering (typical High Court orders): chunk by blank lines, else by line groups
        chunks = [c.strip() for c in re.split(r"\n\s*\n", text) if c.strip()]
        if len(chunks) <= 1:
            chunks, cur = [], ""
            for line in text.split("\n"):
                cur = f"{cur} {line.strip()}".strip()
                if len(cur) >= 600 and cur.endswith((".", ";", ":")):
                    chunks.append(cur)
                    cur = ""
            if cur:
                chunks.append(cur)
        return [(i + 1, re.sub(r"\s+", " ", c)) for i, c in enumerate(chunks)]
    out = []
    head = text[: marks[0][1]].strip()
    if head:
        out.append((0, re.sub(r"\s+", " ", head)))
    for i, (n, _, end) in enumerate(marks):
        stop = marks[i + 1][1] if i + 1 < len(marks) else len(text)
        body = re.sub(r"\s+", " ", text[end:stop]).strip()
        if body:
            out.append((n, body))
    return out


_GOVT = re.compile(r"\b(state|union of india|cbi|central bureau|narcotics control|n\.?c\.?b|directorate|enforcement|nia)\b", re.I)


def guess_side(petitioner: str, respondent: str, disposal: str) -> str | None:
    """accused | prosecution, from who appealed and the outcome. A guess: verify."""
    d = (disposal or "").lower()
    allowed = "allowed" in d
    dismissed = "dismiss" in d
    if not (allowed or dismissed):
        return None
    govt_appeals = bool(_GOVT.search(petitioner or "")) and not _GOVT.search(respondent or "")
    prosecution_wins = (govt_appeals and allowed) or (not govt_appeals and dismissed)
    return "prosecution" if prosecution_wins else "accused"


def iso_date(s: str | None) -> str | None:
    for fmt in ("%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime((s or "").strip(), fmt).date().isoformat()
        except ValueError:
            pass
    return None


def ingest_text(
    con: sqlite3.Connection,
    *,
    id: str,
    name: str,
    text: str,
    citation: str | None = None,
    court: str | None = None,
    date: str | None = None,
    bench: str | None = None,
    side: str | None = None,
    source: str | None = None,
    source_url: str | None = None,
    added_by: str = "ingest",
) -> int:
    """Insert or replace one judgment. Returns paragraph count."""
    paras = split_paragraphs(text)
    content_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
    tags = " ".join(tag_text(text))
    con.execute("DELETE FROM para_fts WHERE judgment_id = ?", (id,))
    con.execute("DELETE FROM judg_fts WHERE judgment_id = ?", (id,))
    old = con.execute(
        "SELECT name, citation, court, date, holding, verified, citation_alt, verified_by, verified_at, verification_url, verified_scope, content_hash FROM judgments WHERE id = ?", (id,)
    ).fetchone()
    con.execute("DELETE FROM judgments WHERE id = ?", (id,))  # cascades paragraphs
    unchanged = bool(old and old["content_hash"] == content_hash and old["name"] == name
                     and old["citation"] == citation and old["court"] == court and old["date"] == date)
    holding, verified, alt, vby, vat, vurl, vscope = (
        (old["holding"] if unchanged else None, old["verified"] if unchanged else 0, old["citation_alt"],
         old["verified_by"] if unchanged else None, old["verified_at"] if unchanged else None,
         old["verification_url"] if unchanged else None, old["verified_scope"] if unchanged else "")
        if old else (None, 0, None, None, None, None, "")
    )
    con.execute(
        "INSERT INTO judgments (id,name,citation,citation_alt,court,date,bench,tags,side,holding,verified,verified_by,verified_at,"
        "source,source_url,verification_url,verified_scope,content_hash,added_by) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (id, name, citation, alt, court, date, bench, tags, side, holding, verified, vby, vat, source, source_url,
         vurl, vscope, content_hash, added_by),
    )
    con.executemany("INSERT INTO paragraphs VALUES (?,?,?)", [(id, n, t) for n, t in paras])
    con.executemany("INSERT INTO para_fts (text, judgment_id, para_no) VALUES (?,?,?)", [(t, id, n) for n, t in paras])
    con.execute(
        "INSERT INTO judg_fts (name, citation, citation_alt, holding, tags, judgment_id) VALUES (?,?,?,?,?,?)",
        (name, citation or "", alt or "", holding or "", tags, id),
    )
    con.commit()
    return len(paras)


def pdf_text(data: bytes) -> str:
    import pymupdf  # lazy: only needed for PDFs

    with pymupdf.open(stream=data, filetype="pdf") as doc:
        return "\n".join(page.get_text() for page in doc)
