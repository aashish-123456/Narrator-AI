"""Image clean-up before Tesseract OCR (the local, free vision fallback).

Tesseract misreads small or low-contrast print: "≥12" becomes "212", the publication's
middle-dot decimals ("1·30") become hyphens, and thin table text drops characters. Cleaning the
image first (upscale, greyscale, de-noise, contrast, de-skew, optional binarise) reduces those
misreads. Uses OpenCV (``opencv-python-headless``); when OpenCV is not installed every function
returns the image unchanged, so OCR still runs.

The steps are switchable (``CSR_OCR_PREPROCESS=0`` turns the whole clean-up off) and were chosen
by measuring Tesseract accuracy on real protocol pages and figures.
"""
from __future__ import annotations

import os


def _enabled() -> bool:
    return os.environ.get("CSR_OCR_PREPROCESS", "1").strip().lower() not in ("0", "false", "no", "off")


def preprocess_for_ocr(png: bytes, *, target_long_side: int = 3000, denoise: bool = True,
                       clahe: bool = True, deskew: bool = True, binarize: bool = False) -> bytes:
    """Return a cleaned PNG for OCR. Never raises; returns ``png`` unchanged on any problem."""
    if not png or not _enabled():
        return png
    try:
        import cv2
        import numpy as np
    except Exception:
        return png
    try:
        arr = np.frombuffer(png, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            return png
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        # 1) upscale small images so glyph strokes are a few pixels wide (Tesseract's sweet spot)
        h, w = gray.shape[:2]
        long_side = max(h, w)
        if long_side < target_long_side:
            f = min(4.0, target_long_side / float(long_side))
            gray = cv2.resize(gray, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)
        # 2) remove speckle / JPEG noise while keeping edges
        if denoise:
            gray = cv2.fastNlMeansDenoising(gray, None, h=7, templateWindowSize=7, searchWindowSize=21)
        # 3) local contrast (faint grey labels on coloured bars become dark-on-light)
        if clahe:
            gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
        # 4) straighten a slightly tilted scan (only small angles; large ones are left alone)
        if deskew:
            thr = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
            coords = np.column_stack(np.where(thr > 0))
            if len(coords) > 500:
                angle = cv2.minAreaRect(coords.astype(np.float32))[-1]
                angle = -(90 + angle) if angle < -45 else -angle
                if angle > 45:
                    angle -= 90
                if 0.3 <= abs(angle) <= 7:
                    (hh, ww) = gray.shape[:2]
                    m = cv2.getRotationMatrix2D((ww // 2, hh // 2), angle, 1.0)
                    gray = cv2.warpAffine(gray, m, (ww, hh), flags=cv2.INTER_CUBIC,
                                          borderMode=cv2.BORDER_REPLICATE)
        # 5) optional black-and-white (Tesseract binarises internally; kept switchable)
        if binarize:
            gray = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
        ok, out = cv2.imencode(".png", gray)
        return out.tobytes() if ok else png
    except Exception:
        return png


def find_tesseract_binary() -> str | None:
    """The tesseract executable on Windows (laptop) or Linux (Docker image), else None."""
    import shutil
    for cand in (shutil.which("tesseract"), r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                 r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe", "/usr/bin/tesseract"):
        if cand and os.path.exists(cand):
            return cand
    return None


def tesseract_cli(png: bytes, psm: int = 11, timeout: int = 120) -> str:
    """Run the tesseract program with a page-layout mode. Mode 11 ("sparse text") reads charts and
    plots far better than the default paragraph mode (measured: forest-plot values 46/60 -> 58/60
    with the clean-up). Returns '' when tesseract is unavailable."""
    exe = find_tesseract_binary()
    if not png or not exe:
        return ""
    import subprocess
    import tempfile
    path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as fh:
            fh.write(png)
            path = fh.name
        r = subprocess.run([exe, path, "stdout", "--psm", str(psm), "-l", "eng"],
                           capture_output=True, timeout=timeout)
        return r.stdout.decode("utf-8", "replace")
    except Exception:
        return ""
    finally:
        if path:
            try:
                os.remove(path)
            except Exception:
                pass


def ocr_image(png: bytes, tessdata: str | None, *, blocks: bool = False) -> str:
    """Tesseract OCR of an image (via PyMuPDF). ``blocks=True`` joins Tesseract's paragraph blocks
    with blank lines. Returns '' when OCR is unavailable."""
    if not png or tessdata is None:
        return ""
    try:
        import fitz
        img = fitz.open(stream=png, filetype="png")
        pdf = fitz.open("pdf", img.convert_to_pdf())
        page = pdf[0]
        tp = page.get_textpage_ocr(language="eng", dpi=300, full=True,
                                   **({"tessdata": tessdata} if tessdata else {}))
        if blocks:
            return "\n\n".join((b[4] or "").strip() for b in page.get_text("blocks", textpage=tp)
                               if (b[4] or "").strip())
        return page.get_text("text", textpage=tp) or ""
    except Exception:
        return ""
