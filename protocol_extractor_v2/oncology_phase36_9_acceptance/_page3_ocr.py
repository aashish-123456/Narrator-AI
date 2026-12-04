"""OCR page 3 of the ELCA protocol with the local Tesseract binary.

Does not call extract_pdf, does not load a model, and does not change the
partial library row.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import fitz

SOURCE = Path(__file__).resolve().parents[1] / "oncology_phase36_6_acceptance" / "sources"
OUT = Path(__file__).resolve().parent / "page3_ocr"
OUT.mkdir(parents=True, exist_ok=True)


def tesseract_binary() -> str:
    found = shutil.which("tesseract")
    if found:
        return found
    candidate = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    if candidate.is_file():
        return str(candidate)
    raise FileNotFoundError("tesseract executable was not found")


def main() -> None:
    pdfs = list(SOURCE.glob("*.pdf"))
    protocol = next(path for path in pdfs if "coronary" in path.name.lower() or "artery" in path.name.lower())
    binary = tesseract_binary()
    document = fitz.open(protocol)
    page = document[2]
    native = page.get_text("text") or ""
    pixmap = page.get_pixmap(dpi=150)
    image = OUT / "page3.png"
    pixmap.save(str(image))
    document.close()
    import pytesseract
    pytesseract.pytesseract.tesseract_cmd = binary
    transcript = pytesseract.image_to_string(str(image))
    report = {
        "source": str(protocol),
        "page": 3,
        "engine": "tesseract",
        "binary": binary,
        "native_chars": len(native.strip()),
        "ocr_chars": len(transcript.strip()),
        "model_call": False,
        "library_row_changed": False,
        "accepted_for_population": False,
    }
    (OUT / "page3.txt").write_text(transcript, encoding="utf-8")
    (OUT / "page3_ocr.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
