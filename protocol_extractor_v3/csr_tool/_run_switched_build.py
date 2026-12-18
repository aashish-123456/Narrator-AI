"""One switched-path build of MED1-202201. Does not set POPULATED."""
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import csr_rulebook_build as build

proto = Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology Study protocol..pdf")
tlf = Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology study tables..pdf")
out = ROOT / "csr_tool" / "studies" / "MED1-202201" / "switched"
report = build.build_rulebook_csr(
    protocol_bytes=proto.read_bytes(),
    protocol_name=proto.name,
    tlf_docs=[{"bytes": tlf.read_bytes(), "name": tlf.name}],
    out_dir=out,
    name="MED1-202201_CSR",
)
safe = {k: v for k, v in report.items() if k != "qc"}
safe["qc_summary"] = (report.get("qc") or {}).get("summary")
print(json.dumps(safe, indent=2))
