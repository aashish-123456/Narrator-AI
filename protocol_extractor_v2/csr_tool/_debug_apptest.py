from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ISO = ROOT / "phase_prod_ui" / "apptest"
ISO.mkdir(parents=True, exist_ok=True)
os.environ["DATABASE_URL"] = "sqlite:///" + ISO.joinpath("pip.sqlite").as_posix()
os.environ["CSR_EVIDENCE_DB"] = str(ISO / "csr_evidence.sqlite")
os.environ["CSR_ENFORCE_STUDY_PACKAGE"] = "0"
os.environ["CSR_USE_POPULATION_MAP"] = "0"
os.environ["CSR_POST_EXTRACTION_USE_LLM"] = "0"
os.environ.pop("OLLAMA_API_KEY", None)
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "pip-platform" / "apps" / "api"))

from streamlit.testing.v1 import AppTest

at = AppTest.from_file(str(ROOT / "protocol_extractor.py"), default_timeout=120)
at.query_params["nav"] = "csr"
at.run()
print("EXCEPTION", type(at.exception), at.exception)
print("CAPTIONS", [getattr(c, "value", None) for c in at.caption])
print("BUTTONS", [getattr(b, "label", None) for b in at.button])
print("EXPANDERS", [getattr(e, "label", None) for e in at.expander])
print("MARKDOWN", [str(getattr(m, "value", m))[:80] for m in at.markdown][:20])
print("ERROR", [str(e) for e in at.error])
print("WARNING", [str(w) for w in at.warning])
