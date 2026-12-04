import hashlib
import json
import shutil
from pathlib import Path

import fitz

out = Path(__file__).resolve().parent / "sources"
out.mkdir(parents=True, exist_ok=True)
files = [
    ("protocol", Path(r"c:\Users\aashish\Downloads\Protocols\coronary artery disease.pdf")),
    ("tlf", Path(r"c:\Users\aashish\Downloads\Tables and figures.pdf")),
    ("sap", Path(r"c:\Users\aashish\Downloads\SAP_002(Common Warts).pdf")),
]
report = []
for kind, src in files:
    dst = out / src.name
    if not dst.exists():
        shutil.copy2(src, dst)
    data = dst.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    doc = fitz.open(dst)
    native = scanned = hybrid = blank = 0
    chars = 0
    first = (doc[0].get_text() or "")[:240]
    for page in doc:
        text = (page.get_text() or "").strip()
        chars += len(text)
        images = page.get_images(full=True)
        drawings = len(page.get_drawings())
        if not text and len(images) < 1 and drawings < 3:
            blank += 1
        elif len(text) < 100 and images:
            scanned += 1
        elif len(text) > 60:
            native += 1
        else:
            hybrid += 1
    item = {
        "kind": kind,
        "name": dst.name,
        "path": str(dst),
        "pages": doc.page_count,
        "bytes": len(data),
        "sha256": digest,
        "chars": chars,
        "native_estimate": native,
        "scanned_estimate": scanned,
        "hybrid_estimate": hybrid,
        "blank_estimate": blank,
        "first_page": first,
    }
    report.append(item)
    print(json.dumps(item, ensure_ascii=True))
(out.parent / "source_profile.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
