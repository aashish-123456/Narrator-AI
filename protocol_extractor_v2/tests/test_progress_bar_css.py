"""User report 2026-12-29: the Composer progress bar showed no blue fill. In Streamlit 1.69 the fill
is the child of [data-testid=stProgressBarTrack]; the old depth selector `.stProgress > div > div > div`
now matches the FILL and painted it the pale track colour."""
import re
from pathlib import Path

CSS = (Path(__file__).resolve().parents[1] / "pip_theme.py").read_text(encoding="utf-8")


def test_no_depth_selector_paints_the_fill_pale():
    assert not re.search(r"\.stProgress\s*>\s*div\s*>\s*div\s*>\s*div\s*\{", CSS)


def test_fill_is_brand_coloured():
    assert re.search(r'stProgressBarTrack"\]\s*>\s*div\{background:linear-gradient\(90deg,#6366f1', CSS)
