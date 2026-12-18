"""One native-text page through the supervisor. Isolated library. Deadline 60s."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import csr_extraction_supervisor as supervisor
import fitz

OUT = Path(__file__).resolve().parent / "native_extract"
OUT.mkdir(parents=True, exist_ok=True)
pdf = OUT / "synthetic_native_wrapped.pdf"
doc = fitz.open()
page = doc.new_page()
lines = [
    "SYNTHETIC FIXTURE — not a clinical study.",
    "Protocol Number: SYN-P369-8801.",
    "This page has a text layer and no scanned image.",
    "It is only a worker-path check.",
]
y = 72
for line in lines:
    page.insert_text((72, y), line)
    y += 18
pdf.write_bytes(doc.tobytes())
doc.close()
store = supervisor.JobStore(OUT / "jobs")
command = [sys.executable, str(ROOT / "csr_extraction_job_runner.py")]
job = store.submit(pdf, command, deadline_seconds=60, request_timeout_seconds=600)
for _ in range(80):
    current = store.poll(job["job_id"])
    if current["state"] != "RUNNING":
        break
    time.sleep(0.5)
(OUT / "job_wrapped.json").write_text(json.dumps(current, indent=2), encoding="utf-8")
print(current["state"], current.get("failure_class"), current.get("detail"))
