"""Authorities chosen by the advocate, loaded from the local library only."""
import re
import sqlite3
from dataclasses import dataclass, field

_SMALL = {"of", "the", "and", "in", "for", "to", "by", "on", "at", "a", "an", "vs", "v"}


def display_name(name: str) -> str:
    """'RAM LAL versus STATE OF RAJASTHAN & ORS.' -> 'Ram Lal v. State of Rajasthan & Ors.'
    Seed cases already carry a proper name and pass through unchanged."""
    if name != name.upper():
        return name
    out = []
    for w in re.sub(r"\s+", " ", name).replace(" versus ", " v. ").split(" "):
        lw = w.lower()
        if lw in _SMALL:
            out.append(lw)
        elif len(w) <= 3 and w.isalpha() and w.isupper():
            out.append(w)  # CBI, NCB, NCT
        elif lw == "v.":
            out.append("v.")
        else:
            out.append(w[:1].upper() + w[1:].lower())
    return " ".join(out)


@dataclass
class Authority:
    id: str
    name: str
    citation: str
    tags: set[str]
    holding: str
    side: str | None
    verified: bool
    date: str | None = None
    grounds: set[str] = field(default_factory=set)


def load_authorities(con: sqlite3.Connection, ids: list[str]) -> list[Authority]:
    """In the order given. Unknown ids are skipped."""
    out = []
    for i in ids:
        r = con.execute("SELECT * FROM judgments WHERE id = ?", (i,)).fetchone()
        if r:
            out.append(
                Authority(
                    id=r["id"],
                    name=display_name(r["name"]),
                    citation=r["citation_alt"] or r["citation"] or "",
                    tags=set(r["tags"].split()),
                    holding=r["holding"] or "",
                    side=r["side"],
                    verified=bool(r["verified"]),
                    date=r["date"],
                )
            )
    return out
