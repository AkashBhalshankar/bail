"""Keyword search over judgments (FTS5, BM25). Semantic search comes later."""
import re
import sqlite3
import sys

from .db import connect

TAGS = {"ndps", "s37", "s67", "prolonged", "art21", "default", "anticipatory", "bail"}


def _fts_query(q: str, mode: str = "AND") -> str:
    """User text -> safe FTS5 query. Quoted phrases kept, other words quoted one by one."""
    parts = [f'"{p}"' for p in re.findall(r'"([^"]+)"', q)]
    rest = re.sub(r'"[^"]*"', " ", q)
    parts += [f'"{w}"' for w in re.findall(r"[\w()]+", rest, re.U) if w.lower() not in {"and", "or", "not", "near"}]
    return f" {mode} ".join(parts)


_QUERY_TAGS = {
    "ndps": r"\bndps\b|narcotic|ganja|charas|heroin|cocaine|commercial quantity",
    "s37": r"section\s+37\b|\bs\.?\s?37\b|twin conditions",
    "s67": r"section\s+67\b|\bs\.?\s?67\b",
    "prolonged": r"prolonged|long (?:custody|incarceration)|incarceration|speedy trial",
    "art21": r"article\s+21\b|art\.?\s?21\b",
    "default": r"default bail|statutory bail|167\s?\(2\)|187\s?\(3\)",
    "anticipatory": r"anticipatory|\b438\b|\b482\b",
}
TAG_BOOST = 3.0  # BM25 is negative, lower is better: each tag the query asks for and the case has


def query_tags(q: str) -> set[str]:
    return {t for t, p in _QUERY_TAGS.items() if re.search(p, q, re.I)}


def search(
    con: sqlite3.Connection,
    q: str,
    *,
    tag: str | None = None,
    court: str | None = None,
    side: str | None = None,
    limit: int = 10,
    per_case: int = 3,
) -> list[dict]:
    """Return judgments with their best matching paragraphs. Tries AND, then OR if nothing matched."""
    for mode in ("AND", "OR"):
        fq = _fts_query(q, mode)
        if not fq:
            return []
        rows = _run(con, fq, tag, court, side, limit * per_case * 5)
        if rows:
            break
    else:
        return []
    by_case: dict[str, dict] = {}
    for r in rows:
        c = by_case.setdefault(
            r["judgment_id"], {"id": r["judgment_id"], **{k: r[k] for k in _JCOLS}, "score": r["score"], "paragraphs": []}
        )
        c["score"] = min(c["score"], r["score"])
        if len(c["paragraphs"]) < per_case:
            c["paragraphs"].append({"para_no": r["para_no"], "snippet": r["snippet"]})
    wanted = query_tags(q)
    for c in by_case.values():
        c["tags"] = c["tags"].split()
        c["score"] -= TAG_BOOST * len(wanted & set(c["tags"]))
        if c["verified"]:
            c["score"] -= 1.0
    out = sorted(by_case.values(), key=lambda c: c["score"])
    return out[:limit]


_JCOLS = ["name", "citation", "citation_alt", "court", "date", "side", "tags", "holding", "verified", "verified_by", "verified_at", "source_url", "verification_url", "verified_scope"]


def _run(con, fq, tag, court, side, n):
    where, args = ["para_fts MATCH ?"], [fq]
    if tag:
        where.append("(' ' || j.tags || ' ') LIKE ?")
        args.append(f"% {tag} %")
    if court:
        where.append("j.court LIKE ?")
        args.append(f"%{court}%")
    if side:
        where.append("j.side = ?")
        args.append(side)
    sql = (
        "SELECT p.judgment_id, p.para_no, bm25(para_fts) AS score, "
        "snippet(para_fts, 0, char(1), char(2), ' ... ', 28) AS snippet, "
        + ", ".join(f"j.{c}" for c in _JCOLS)
        + " FROM para_fts p JOIN judgments j ON j.id = p.judgment_id WHERE "
        + " AND ".join(where)
        + " ORDER BY score LIMIT ?"
    )
    return con.execute(sql, [*args, n]).fetchall()


def find_case(con: sqlite3.Connection, name: str, limit: int = 5) -> list[dict]:
    """Look up judgments by case name or citation."""
    fq = _fts_query(name, "AND")
    if not fq:
        return []
    rows = con.execute(
        "SELECT j.id, j.name, j.citation, j.citation_alt, j.court, j.date, j.tags, j.verified, "
        "j.verified_by, j.verified_at, j.verification_url, j.verified_scope, j.source_url "
        "FROM judg_fts f JOIN judgments j ON j.id = f.judgment_id WHERE judg_fts MATCH ? ORDER BY bm25(judg_fts) LIMIT ?",
        (fq, limit),
    ).fetchall()
    return [dict(r) for r in rows]


def get_paragraph(con: sqlite3.Connection, judgment_id: str, para_no: int) -> str | None:
    r = con.execute("SELECT text FROM paragraphs WHERE judgment_id=? AND para_no=?", (judgment_id, para_no)).fetchone()
    return r["text"] if r else None


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    query = " ".join(sys.argv[1:]) or "section 37 prolonged custody"
    con = connect()
    for c in search(con, query, limit=8):
        print(f"\n{c['name']}  {c['citation'] or ''}  {c['date'] or ''}  [{' '.join(c['tags'])}] side={c['side']}")
        for p in c["paragraphs"]:
            print(f"   para {p['para_no']}: {p['snippet'].replace(chr(1), '[').replace(chr(2), ']')}")


def best_paragraph(con: sqlite3.Connection, judgment_id: str, query: str) -> int | None:
    """Paragraph of one judgment that best matches the words in query (OR match). None if no match."""
    fq = _fts_query(query, "OR")
    if not fq:
        return None
    r = con.execute(
        "SELECT para_no FROM para_fts WHERE para_fts MATCH ? AND judgment_id = ? AND para_no > 0 "
        "ORDER BY bm25(para_fts) LIMIT 1",
        (fq, judgment_id),
    ).fetchone()
    return r["para_no"] if r else None
