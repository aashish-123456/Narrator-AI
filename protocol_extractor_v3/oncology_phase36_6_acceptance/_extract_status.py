import json
import sqlite3
import urllib.request
from pathlib import Path

db = Path(__file__).resolve().parent / "pipeline_library" / "pip.sqlite"
out = {}
if db.exists():
    con = sqlite3.connect(db)
    out["documents"] = [
        dict(zip(["id", "filename", "status", "page_count", "coverage", "type"], row))
        for row in con.execute("select id, filename, status, page_count, coverage_pct, document_type from documents")
    ]
    out["page_kinds"] = dict(con.execute("select kind, count(*) from pages group by kind"))
    out["region_status"] = dict(con.execute("select status, count(*) from regions group by status"))
    out["agents"] = [list(row) for row in con.execute("select extracting_agent, status, count(*) from regions group by extracting_agent, status")]
    out["pending"] = [
        dict(zip(["agent", "status", "confidence"], row))
        for row in con.execute("select extracting_agent, status, confidence from regions where status != 'extracted' limit 50")
    ]
try:
    out["ollama_ps"] = json.loads(urllib.request.urlopen("http://127.0.0.1:11434/api/ps", timeout=3).read().decode())
except Exception as exc:
    out["ollama_ps_error"] = f"{type(exc).__name__}: {exc}"
print(json.dumps(out, indent=2, default=str))
