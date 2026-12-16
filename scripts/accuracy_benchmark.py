"""Compare advocate-reviewed bail-route cases with the current deterministic rules."""
import argparse
import json
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from app.api import CaseIn, bail_route


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, help="reviewed JSONL benchmark")
    args = parser.parse_args()
    totals: dict[str, list[int]] = {}
    skipped, reviewed_cases, mismatches = 0, 0, []
    for line_no, raw in enumerate(args.file.read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip():
            continue
        row = json.loads(raw)
        url = urlparse(row.get("source_url") or "")
        try:
            date.fromisoformat(row.get("reviewed_at", ""))
            date.fromisoformat(row.get("as_of", ""))
            official_source = url.scheme == "https" and ((url.hostname or "").endswith((".gov.in", ".nic.in")))
        except ValueError:
            official_source = False
        if not (row.get("reviewer") and row.get("case") and row.get("expected") and official_source):
            skipped += 1
            continue
        reviewed_cases += 1
        try:
            result = bail_route(CaseIn(**row["case"]), today=date.fromisoformat(row["as_of"]))
        except Exception as exc:
            mismatches.append({"line": line_no, "id": row.get("id"), "error": str(exc)})
            continue
        for key, expected in row["expected"].items():
            actual = result.get(key)
            if hasattr(actual, "value"):
                actual = actual.value
            stats = totals.setdefault(key, [0, 0])
            stats[1] += 1
            stats[0] += actual == expected
            if actual != expected:
                mismatches.append({"line": line_no, "id": row.get("id"), "field": key,
                                   "expected": expected, "actual": actual})
    print(json.dumps({"reviewed_cases": reviewed_cases,
                      "checked_fields": sum(n for _, n in totals.values()),
                      "skipped_unreviewed_rows": skipped,
                      "agreement": {k: {"matched": ok, "checked": n, "rate": round(ok / n, 4) if n else None}
                                    for k, (ok, n) in totals.items()},
                      "mismatches": mismatches}, indent=2))
    return 1 if mismatches else 0


if __name__ == "__main__":
    raise SystemExit(main())
