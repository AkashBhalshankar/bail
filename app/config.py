import os
from pathlib import Path

# Private client data. Git-ignored. Override with BAIL_CASES_DIR.
CASES_DIR = Path(os.environ.get("BAIL_CASES_DIR", Path(__file__).resolve().parent.parent / "cases"))

# Shared law data (acts, judgments, search index).
DATA_DIR = Path(os.environ.get("BAIL_DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
