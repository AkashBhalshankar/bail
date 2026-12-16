"""Measure hybrid retrieval against advocate-reviewed relevant judgment IDs."""
import argparse
import json
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from app.research.db import connect
from app.research.semantic import hybrid_search, semantic_status


def official(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and host.endswith((".gov.in", ".nic.in"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, help="reviewed JSONL retrieval benchmark")
    args = parser.parse_args()
    con = connect()
    status = semantic_status(con)
    evaluated = skipped = hits = expected = 0
    reciprocal_rank = 0.0
    misses = []
    try:
        for line_no, raw in enumerate(args.file.read_text(encoding="utf-8").splitlines(), 1):
            if not raw.strip():
                continue
            row = json.loads(raw)
            try:
                date.fromisoformat(row.get("reviewed_at", ""))
                source_ok = official(row.get("source_url", ""))
            except ValueError:
                source_ok = False
            relevant = set(row.get("expected_ids", []))
            if not (row.get("reviewer") and row.get("query") and relevant and source_ok):
                skipped += 1
                continue
            evaluated += 1
            k = int(row.get("k", 10))
            results = hybrid_search(con, row["query"], limit=k)
            ranked = [item["id"] for item in results]
            found = relevant & set(ranked)
            hits += len(found)
            expected += len(relevant)
            first = next((i for i, case_id in enumerate(ranked, 1) if case_id in relevant), None)
            reciprocal_rank += 1 / first if first else 0
            if not found:
                misses.append({"line": line_no, "id": row.get("id"), "expected": sorted(relevant)})
    finally:
        con.close()
    report = {
        "reviewed_queries": evaluated,
        "skipped_unreviewed_rows": skipped,
        "semantic_ready": status.get("ready", False),
        "recall_at_k": round(hits / expected, 4) if expected else None,
        "mean_reciprocal_rank": round(reciprocal_rank / evaluated, 4) if evaluated else None,
        "misses": misses,
    }
    print(json.dumps(report, indent=2))
    return 1 if misses else 0


if __name__ == "__main__":
    raise SystemExit(main())
