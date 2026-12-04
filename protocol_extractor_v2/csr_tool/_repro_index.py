import traceback
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "csr_tool"))

import csr_rulebook_build as b
import csr_rulebook_llm as llm

PROTO = Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology Study protocol..pdf")

llm.draft_missing_sections = lambda *a, **k: {"available": False, "detail": "skipped", "drafted": [], "skipped": [], "llm": k.get("llm") or (a[4] if len(a) > 4 else {})}

for label, kwargs in [
    ("protocol_only", {"tlf_docs": [], "sap_bytes": None}),
    ("no_tlf_bytes", {"tlf_docs": [{"bytes": None, "name": "x.pdf"}], "sap_bytes": None}),
]:
    OUT = ROOT / "csr_tool" / "studies" / "MED1-202201" / f"repro_{label}"
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        b.build_rulebook_csr(
            protocol_bytes=PROTO.read_bytes(),
            protocol_name=PROTO.name,
            out_dir=OUT,
            name="repro",
            **kwargs,
        )
        print(label, "OK")
    except Exception:
        print(label, "FAIL")
        traceback.print_exc()
