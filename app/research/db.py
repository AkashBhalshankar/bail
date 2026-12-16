"""SQLite store: judgments, numbered paragraphs, FTS5 indexes."""
import sqlite3
from pathlib import Path

from app import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS judgments (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  citation TEXT,            -- as given by the source (SC dataset uses SCR format)
  citation_alt TEXT,        -- e.g. SCC citation, filled from the seed list
  court TEXT,
  date TEXT,                -- ISO yyyy-mm-dd when known
  bench TEXT,
  tags TEXT NOT NULL DEFAULT '',   -- space separated: ndps s37 s67 prolonged art21 default anticipatory bail
  side TEXT,                -- accused | prosecution | NULL (auto guess, verify)
  holding TEXT,
  verified INTEGER NOT NULL DEFAULT 0,
  verified_by TEXT,         -- advocate who checked it
  verified_at TEXT,         -- ISO date
  source TEXT,
  source_url TEXT,
  verification_url TEXT,
  verified_scope TEXT NOT NULL DEFAULT '',
  content_hash TEXT NOT NULL DEFAULT '',
  added_by TEXT
);
CREATE TABLE IF NOT EXISTS paragraphs (
  judgment_id TEXT NOT NULL REFERENCES judgments(id) ON DELETE CASCADE,
  para_no INTEGER NOT NULL,     -- 0 = header before paragraph 1
  text TEXT NOT NULL,
  PRIMARY KEY (judgment_id, para_no)
);
CREATE VIRTUAL TABLE IF NOT EXISTS para_fts USING fts5(
  text, judgment_id UNINDEXED, para_no UNINDEXED, tokenize='porter unicode61'
);
CREATE VIRTUAL TABLE IF NOT EXISTS judg_fts USING fts5(
  name, citation, citation_alt, holding, tags, judgment_id UNINDEXED, tokenize='porter unicode61'
);
CREATE TABLE IF NOT EXISTS paragraph_embeddings (
  judgment_id TEXT NOT NULL,
  para_no INTEGER NOT NULL,
  model TEXT NOT NULL,
  text_hash TEXT NOT NULL,
  dimensions INTEGER NOT NULL,
  vector BLOB NOT NULL,
  PRIMARY KEY (judgment_id, para_no, model)
);
CREATE INDEX IF NOT EXISTS paragraph_embeddings_model_idx ON paragraph_embeddings(model);
CREATE TABLE IF NOT EXISTS legal_source_reviews (
  source_id TEXT NOT NULL,
  reviewed_at TEXT NOT NULL,
  advocate TEXT NOT NULL,
  notes TEXT NOT NULL DEFAULT '',
  PRIMARY KEY(source_id, reviewed_at)
);
"""


def default_path() -> Path:
    return config.DATA_DIR / "index" / "research.db"


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    p = Path(path) if path else default_path()
    if str(p) != ":memory:":
        p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(p))
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA)
    cols = {r["name"] for r in con.execute("PRAGMA table_info(judgments)")}
    for c in ("verified_by", "verified_at", "verification_url", "verified_scope", "content_hash"):  # older databases
        if c not in cols:
            declaration = "TEXT NOT NULL DEFAULT ''" if c in {"verified_scope", "content_hash"} else "TEXT"
            con.execute(f"ALTER TABLE judgments ADD COLUMN {c} {declaration}")
    # Old manual flags had no traceable source; they must be reviewed again.
    con.execute("UPDATE judgments SET verified=0, verified_by=NULL, verified_at=NULL WHERE verified=1 AND verification_url IS NULL")
    return con
