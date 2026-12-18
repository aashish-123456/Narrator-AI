"""Generic TLF structure on the oncology tables PDF. No POPULATED. Disposable."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "csr_tool"))

from csr_engine import prepare
from tlf_structure import overlay, structure_tlfs

PROTO = Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology Study protocol..pdf")
TLF = Path(r"C:\Users\aashish\Downloads\Oncology Study Protocol and Tables\Oncology study tables..pdf")
RB = Path(__file__).resolve().parent / "csr_rulebook.json"


def main() -> None:
    prepared = prepare(RB, PROTO, tlf_paths=[TLF], metadata={})
    laid = structure_tlfs(prepared["tlfs"])
    merged = overlay(laid, {})
    print(json.dumps({
        "protocol_blocks": len(prepared["docs"]["PROTOCOL"]),
        "sap_blocks": len(prepared["docs"]["SAP"]),
        "tlf_blocks": len(prepared["tlfs"]),
        "structured": len(laid),
        "ids": [t.tid for t in prepared["tlfs"]],
        "n_cols": {k: v.get("n_cols") for k, v in merged.items()},
    }, indent=2))


if __name__ == "__main__":
    main()
