"""Download bail-related Supreme Court judgments from the AWS Open Data set and ingest them.

Source: s3://indian-supreme-court-judgments (CC-BY-4.0, Dattam Labs, sponsored by AWS Open Data).
Streams each year's English tar over HTTPS, keeps only judgments that discuss bail, and stores
the PDF in data/judgments/ and the text + paragraphs in the search DB. No AWS account or CLI needed.

  python scripts/download_sc.py --years 2023 2022 --max 50
"""
import argparse
import sys
import tarfile
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pyarrow.parquet as pq

from app import config
from app.research.db import connect
from app.research.ingest import guess_side, ingest_text, iso_date, pdf_text

BASE = "https://indian-supreme-court-judgments.s3.amazonaws.com"
ATTRIBUTION = (
    "Indian Supreme Court Judgments, Dattam Labs, AWS Open Data Registry "
    "https://registry.opendata.aws/indian-supreme-court-judgments/ , licensed CC-BY-4.0. "
    "Judgment text originates from the Supreme Court of India (ecourts / sci.gov.in).\n"
)


def get(url: str, dest: Path) -> Path:
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(url, dest)
    return dest


def load_meta(year: int, raw: Path) -> dict[str, dict]:
    f = get(f"{BASE}/metadata/parquet/year={year}/metadata.parquet", raw / f"sc_{year}.parquet")
    cols = ["title", "petitioner", "respondent", "judge", "citation", "case_id", "decision_date",
            "disposal_nature", "court", "path"]
    return {r["path"]: r for r in pq.read_table(f, columns=cols).to_pylist()}


def run(years: list[int], max_per_year: int, min_bail: int, db_path: str | None) -> int:
    raw = config.DATA_DIR / "raw"
    pdfs = config.DATA_DIR / "judgments"
    pdfs.mkdir(parents=True, exist_ok=True)
    (config.DATA_DIR / "ATTRIBUTION.txt").write_text(ATTRIBUTION, encoding="utf-8")
    con = connect(db_path)
    total = 0
    for year in years:
        meta = load_meta(year, raw)
        kept = seen = 0
        url = f"{BASE}/data/tar/year={year}/english/english.tar"
        print(f"{year}: streaming {url} ({len(meta)} judgments in metadata)", flush=True)
        with urllib.request.urlopen(url) as resp, tarfile.open(fileobj=resp, mode="r|") as tar:
            for m in tar:
                if not m.isfile() or not m.name.lower().endswith(".pdf"):
                    continue
                seen += 1
                data = tar.extractfile(m).read()
                key = Path(m.name).name.removesuffix("_EN.pdf").removesuffix(".pdf")
                try:
                    text = pdf_text(data)
                except Exception as e:  # damaged PDF: skip, keep going
                    print(f"  skip {key}: {e}", flush=True)
                    continue
                if text.lower().count("bail") < min_bail:
                    continue
                r = meta.get(key, {})
                (pdfs / f"{key}.pdf").write_bytes(data)
                n = ingest_text(
                    con,
                    id=key,
                    name=(r.get("title") or key).replace("  ", " ").strip(),
                    text=text,
                    citation=r.get("citation"),
                    court=r.get("court") or "Supreme Court of India",
                    date=iso_date(r.get("decision_date")),
                    bench=r.get("judge"),
                    side=guess_side(r.get("petitioner"), r.get("respondent"), r.get("disposal_nature")),
                    source="aws-open-data/indian-supreme-court-judgments",
                    source_url=f"{BASE}/data/pdf/year={year}/english/{Path(m.name).name}",
                )
                kept += 1
                total += 1
                print(f"  [{kept}] {key} ({n} paras) {r.get('title', '')[:60]}", flush=True)
                if kept >= max_per_year:
                    break
        print(f"{year}: scanned {seen}, kept {kept}", flush=True)
    return total


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int, nargs="+", required=True)
    ap.add_argument("--max", type=int, default=50, help="max judgments kept per year")
    ap.add_argument("--min-bail", type=int, default=5, help="min mentions of 'bail' in the text")
    ap.add_argument("--db", default=None)
    a = ap.parse_args()
    print("total kept:", run(a.years, a.max, a.min_bail, a.db))
