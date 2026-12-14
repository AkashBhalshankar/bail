"""Fetch the seed authorities (data/seed_authorities.json) one PDF each from the AWS Open Data set,
ingest them, and attach the SCC citation. Light: one metadata file per year plus one PDF per case.

  python scripts/fetch_seed.py
"""
import json
import re
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config
from app.research.db import connect
from app.research.ingest import guess_side, ingest_text, iso_date, pdf_text
from scripts.download_sc import BASE, load_meta


def main() -> None:
    seeds = json.loads((config.DATA_DIR / "seed_authorities.json").read_text(encoding="utf-8"))
    raw, pdfs = config.DATA_DIR / "raw", config.DATA_DIR / "judgments"
    pdfs.mkdir(parents=True, exist_ok=True)
    con = connect()
    metas: dict[int, dict] = {}
    for s in seeds:
        y = s["year"]
        try:
            metas.setdefault(y, load_meta(y, raw))
        except Exception as e:
            print(f"MISS  {s['name']}: no metadata for {y} ({e})")
            continue
        if s.get("path"):  # pinned when several orders share a title
            hits = [metas[y][s["path"]]] if s["path"] in metas[y] else []
        else:
            hits = [r for r in metas[y].values() if re.search(s["match"], (r["title"] or "").upper())]
        if len(hits) != 1:
            print(f"MISS  {s['name']}: {len(hits)} title matches in {y}" + "".join(f"\n        {h['title']}" for h in hits[:4]))
            continue
        r = hits[0]
        url = f"{BASE}/data/pdf/year={y}/english/{r['path']}_EN.pdf"
        try:
            data = urllib.request.urlopen(url).read()
        except Exception as e:
            print(f"MISS  {s['name']}: download failed ({e})")
            continue
        (pdfs / f"{r['path']}.pdf").write_bytes(data)
        text = pdf_text(data)
        ingest_text(
            con, id=r["path"], name=s["name"], text=text, citation=r["citation"],
            court=r["court"], date=iso_date(r["decision_date"]), bench=r["judge"],
            side=s["side"] or guess_side(r["petitioner"], r["respondent"], r["disposal_nature"]),
            source="aws-open-data/indian-supreme-court-judgments", source_url=url, added_by="seed",
        )
        con.execute(
            "UPDATE judgments SET citation_alt=?, holding=? WHERE id=?",
            (s["citation_alt"], s["use"], r["path"]),
        )
        con.execute(
            "UPDATE judg_fts SET citation_alt=?, holding=? WHERE judgment_id=?", (s["citation_alt"], s["use"], r["path"])
        )
        con.commit()
        print(f"OK    {s['name']}  <-  {r['title'][:50]}  ({s['status']})")


if __name__ == "__main__":
    main()
