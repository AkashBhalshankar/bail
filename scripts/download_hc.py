"""Fetch Telangana High Court criminal orders about bail / NDPS from the AWS Open Data set and ingest them.

Source: s3://indian-high-court-judgments (CC-BY-4.0, Dattam Labs, sponsored by AWS Open Data).
The year tars are far too big (Telangana 2023 alone is ~18 GB), so this reads the small metadata file,
picks criminal case types, downloads single PDFs over HTTPS (a few workers, polite), and keeps only
the orders whose text is about bail (and NDPS unless --all-bail).

  python scripts/download_hc.py --years 2023 --scan 600 --keep 40
"""
import argparse
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pyarrow.parquet as pq

from app import config
from app.research.db import connect
from app.research.ingest import ingest_text, pdf_text
from scripts.download_sc import get

BASE = "https://indian-high-court-judgments.s3.amazonaws.com"
COURT, BENCH = "36_29", "taphc"  # High Court for State of Telangana
ATTRIBUTION = (
    "Indian High Court Judgments, Dattam Labs, AWS Open Data Registry "
    "https://registry.opendata.aws/indian-high-court-judgments/ , licensed CC-BY-4.0. "
    "Order text originates from the eCourts High Court services.\n"
)
TITLE = re.compile(r"^(?P<no>[A-Z()\.]+/\d+/\d{4})\s+of\s+(?P<p>.+?)\s+Vs\.?\s+(?P<r>.+)$", re.I | re.S)


def parse_title(title: str) -> tuple[str, str]:
    """'CRLP/3641/2023 of A Vs The State' -> ('CRLP/3641/2023', 'A v. The State')"""
    t = re.sub(r"\s+", " ", title or "").strip()
    m = TITLE.match(t)
    if not m:
        return t, t
    clean = lambda s: re.sub(r"[,\s]+$", "", s).strip()
    return m["no"].upper(), f"{clean(m['p'])} v. {clean(m['r'])}"


def guess_side(text: str) -> str | None:
    """Orders are short: read the operative tail. A guess, verify."""
    tail = re.sub(r"\s+", " ", text[-1500:]).lower()
    if re.search(r"dismissed|rejected|not (?:inclined|entitled)", tail):
        return "prosecution"
    if re.search(r"(?:enlarged|released|granted) (?:on )?bail|bail is granted|petition is allowed|is allowed", tail):
        return "accused"
    return None


def fetch(url: str, tries: int = 3) -> bytes | None:
    for _ in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return r.read()
        except Exception:
            pass
    return None


def run(years, types, scan, keep, workers, min_bail, all_bail, db_path):
    raw, pdfs = config.DATA_DIR / "raw", config.DATA_DIR / "judgments"
    pdfs.mkdir(parents=True, exist_ok=True)
    att = config.DATA_DIR / "ATTRIBUTION.txt"
    old = att.read_text(encoding="utf-8") if att.exists() else ""
    if ATTRIBUTION not in old:
        att.write_text(old + ATTRIBUTION, encoding="utf-8")
    con = connect(db_path)
    have = {r[0] for r in con.execute("SELECT id FROM judgments")}
    kept_total = 0
    for year in years:
        f = get(f"{BASE}/metadata/parquet/year={year}/court={COURT}/bench={BENCH}/metadata.parquet",
                raw / f"hc_{COURT}_{year}.parquet")
        rows = pq.read_table(f, columns=["title", "judge", "pdf_link", "decision_date", "court"]).to_pylist()
        cands = [r for r in rows if re.match(rf"({'|'.join(types)})/", r["title"] or "") and r["pdf_link"]]
        cands = [r for r in cands if Path(r["pdf_link"]).stem not in have][:scan]
        print(f"{year}: {len(rows)} orders, scanning {len(cands)} of types {types}", flush=True)
        kept = scanned = 0

        def work(r):
            return r, fetch(f"{BASE}/data/pdf/year={year}/court={COURT}/bench={BENCH}/{Path(r['pdf_link']).name}")

        with ThreadPoolExecutor(workers) as ex:
            for r, data in ex.map(work, cands):
                scanned += 1
                if data is None:
                    continue
                try:
                    text = pdf_text(data)
                except Exception:
                    continue
                low = text.lower()
                if low.count("bail") < min_bail or not (all_bail or re.search(r"ndps|narcotic|psychotropic", low)):
                    continue
                key = Path(r["pdf_link"]).stem
                case_no, name = parse_title(r["title"])
                d = r["decision_date"]
                date = d.date().isoformat() if hasattr(d, "date") else (str(d or "")[:10] or None)
                (pdfs / f"{key}.pdf").write_bytes(data)
                n = ingest_text(
                    con, id=key, name=f"{name} ({case_no})", text=text,
                    citation=f"{case_no}, Telangana High Court, {date}", court="High Court for State of Telangana",
                    date=date, bench=r["judge"], side=guess_side(text),
                    source="aws-open-data/indian-high-court-judgments",
                    source_url=f"{BASE}/data/pdf/year={year}/court={COURT}/bench={BENCH}/{Path(r['pdf_link']).name}",
                )
                kept += 1
                kept_total += 1
                print(f"  [{kept}] scanned {scanned}: {case_no} ({n} paras) {name[:60]}", flush=True)
                if kept >= keep:
                    break
        print(f"{year}: scanned {scanned}, kept {kept}", flush=True)
    return kept_total


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int, nargs="+", required=True)
    ap.add_argument("--types", nargs="+", default=["CRLP", "CRLA", "CRLRC"], help="case type prefixes")
    ap.add_argument("--scan", type=int, default=500, help="max PDFs to download per year")
    ap.add_argument("--keep", type=int, default=40, help="max orders kept per year")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--min-bail", type=int, default=3)
    ap.add_argument("--all-bail", action="store_true", help="keep bail orders that are not NDPS too")
    ap.add_argument("--db", default=None)
    a = ap.parse_args()
    print("total kept:", run(a.years, a.types, a.scan, a.keep, a.workers, a.min_bail, a.all_bail, a.db))
