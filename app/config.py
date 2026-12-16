import os
from pathlib import Path

# Private client data. Git-ignored. Override with BAIL_CASES_DIR.
CASES_DIR = Path(os.environ.get("BAIL_CASES_DIR", Path(__file__).resolve().parent.parent / "cases"))

# Shared law data (acts, judgments, search index).
DATA_DIR = Path(os.environ.get("BAIL_DATA_DIR", Path(__file__).resolve().parent.parent / "data"))

# Local inference only. Ollama listens on loopback by default; no hosted API key is used.
OLLAMA_URL = os.environ.get("BAIL_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = os.environ.get("BAIL_OLLAMA_MODEL", "qwen2.5:7b")
OLLAMA_EMBED_MODEL = os.environ.get("BAIL_OLLAMA_EMBED_MODEL", "nomic-embed-text")
