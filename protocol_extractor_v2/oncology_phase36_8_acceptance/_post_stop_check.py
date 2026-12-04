import sqlite3
from pathlib import Path

db = Path(__file__).resolve().parents[1] / "oncology_phase36_6_acceptance" / "pipeline_library" / "pip.sqlite"
c = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
print("doc", c.execute("select status, coverage_pct, completed_at, error from documents").fetchall())
print("ocr", c.execute("select status, substr(coalesce(notes,''),1,180) from regions where extracting_agent='OCRConsensus'").fetchall())
print("agents", c.execute("select agent, status, duration_ms from agent_runs order by rowid").fetchall())
print("dup_sample", c.execute(
    """select substr(tb.raw_text, 1, 80), count(*)
       from text_blocks tb
       join regions r on r.id=tb.region_id
       join pages p on p.id=r.page_id
       where length(tb.raw_text)>40
       group by tb.raw_text
       having count(*)>1"""
).fetchall())
print("dup_pages", c.execute(
    """select group_concat(p.page_number), count(*), length(tb.raw_text)
       from text_blocks tb
       join regions r on r.id=tb.region_id
       join pages p on p.id=r.page_id
       where length(tb.raw_text)>40
       group by tb.raw_text
       having count(*)>1"""
).fetchall())
