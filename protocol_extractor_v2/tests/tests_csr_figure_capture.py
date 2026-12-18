"""Figure capture DPI / shared clip helper (CSR_FIGURE_DPI)."""
import os


def test_figure_render_dpi_default():
    os.environ.pop("CSR_FIGURE_DPI", None)
    from csr_figures import _figure_render_dpi

    assert _figure_render_dpi() == 200


def test_figure_render_dpi_env_and_clamp():
    from csr_figures import _figure_render_dpi

    os.environ["CSR_FIGURE_DPI"] = "220"
    assert _figure_render_dpi() == 220
    os.environ["CSR_FIGURE_DPI"] = "50"
    assert _figure_render_dpi() == 144
    os.environ["CSR_FIGURE_DPI"] = "999"
    assert _figure_render_dpi() == 320


def test_normalize_figure_bytes_passthrough_png():
    from csr_figures import _normalize_figure_bytes

    hdr = b"\x89PNG\r\n\x1a\n" + b"x" * 20
    assert _normalize_figure_bytes(hdr) is hdr


def test_all_protocol_figures_finalize_without_error():
    from pathlib import Path

    import pip_bridge
    import csr_figures as cf

    proto = Path(
        r"C:\Users\aashish\Downloads\A Phase 3, Randomized, Double-blind, "
        r"Placebo-controlled, Cross-over Study of Oral Deucrictibant.pdf"
    )
    if not proto.is_file():
        return
    pr = pip_bridge.extract_pdf(proto.read_bytes(), proto.name, force=False)
    figs = cf.collect_figures(protocol_result=pr)
    assert len(figs) >= 1
    for f in figs:
        assert f.png and len(f.png) > 500, f.number


def test_figure1_capture_excludes_trailing_subsection():
    from io import BytesIO
    from pathlib import Path

    from PIL import Image

    p = Path(__file__).resolve().parents[1] / "phase38_1" / "FIGURE_1_API_CAPTURE_PREVIEW.png"
    if not p.is_file():
        return
    h = Image.open(BytesIO(p.read_bytes())).size[1]
    # Full-page scan used to be ~2094 px tall (figure + baked-in 6.1.1 block).
    assert h < 1850, h