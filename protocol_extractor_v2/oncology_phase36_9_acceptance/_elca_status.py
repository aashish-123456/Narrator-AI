import sqlite3
from pathlib import Path

db = Path(__file__).resolve().parents[1] / "oncology_phase36_6_acceptance" / "pipeline_library" / "pip.sqlite"
row = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True).execute(
    "select status, coverage_pct from documents where filename=?",
    ("coronary artery disease.pdf",),
).fetchone()
print(row)
