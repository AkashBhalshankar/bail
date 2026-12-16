# Bail accuracy benchmark

This is a review harness, not a legal authority or an automated claim that the rules are correct. An advocate must fill each case from a primary source and record reviewer, review date, source URL, and expected outputs before it counts.

Each JSONL row has `id`, `reviewer`, `reviewed_at`, `source_url`, `as_of`, `case` (inputs accepted by `/api/bail/route`), and `expected` (any of `route`, `category`, `s37`, `s37_status`, `default_bail_limit_days`, `status`). Rows without complete review metadata are skipped.

Example shape (replace all placeholders with advocate-reviewed values):

```json
{"id":"case-001","reviewer":"Advocate name","reviewed_at":"2026-12-16","source_url":"https://court.gov.in/report.pdf","as_of":"2026-12-16","case":{"arrested":true,"bailable":false},"expected":{"route":"regular_court"}}
```

Run `python scripts/accuracy_benchmark.py accuracy/benchmarks.jsonl` after adding advocate-reviewed cases. The report gives exact agreement per field and lists mismatches; keep separate sets for ordinary cases and edge cases. Never use model-generated labels as expected answers.

For RAG retrieval, add reviewed queries with `query`, `expected_ids`, `reviewer`, `reviewed_at`, and an official report `source_url` to `research_benchmarks.jsonl`, then run `python scripts/research_benchmark.py accuracy/research_benchmarks.jsonl`. It reports Recall@k and mean reciprocal rank; the benchmark itself does not prove legal propositions are correct.
