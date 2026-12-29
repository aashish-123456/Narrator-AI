import re
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_authlib_is_a_declared_dependency():
    """Review #1: Google sign-in imports authlib; hosted images install only these files."""
    req = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    assert re.search(r"^authlib==", req, re.M)


def test_reuse_decision_waits_for_in_flight_extraction():
    """Review #5: a second upload of a file still being extracted waits for it (no delete, no re-run)."""
    import pip_bridge as pb
    from pip_api.db.models import DocStatus

    class D:
        def __init__(self, i, s):
            self.id, self.status = i, s
    assert pb._reuse_decision(D("x", DocStatus.COMPLETE), force=False) == "reuse"
    pb._IN_FLIGHT.add("y")
    try:
        assert pb._reuse_decision(D("y", DocStatus.PROCESSING), force=False) == "wait"
        assert pb._reuse_decision(D("y", DocStatus.QUEUED), force=True) == "wait"
    finally:
        pb._IN_FLIGHT.discard("y")
    assert pb._reuse_decision(D("z", DocStatus.PROCESSING), force=False) == "replace"   # stale
    assert pb._reuse_decision(D("z", DocStatus.FAILED), force=False) == "replace"
    assert pb._reuse_decision(None, force=False) == "new"


def test_wait_until_done_returns_when_other_run_finishes():
    import pip_bridge as pb
    pb._IN_FLIGHT.add("w")
    threading.Timer(0.3, lambda: pb._IN_FLIGHT.discard("w")).start()
    t0 = time.monotonic()
    assert pb._wait_until_done("w", timeout_s=10, poll_s=0.05) is True
    assert time.monotonic() - t0 < 5


def test_no_launcher_starts_the_page_script_directly():
    """Review #6: launchers must not start the bare page script (it has no sign-in routes).
    protocol_extractor.py is now the full entry point (st.App + sign-in), so it is allowed."""
    repo = ROOT.parent
    files = ["install_services.ps1", "install_services_admin.ps1", "start_frontend.ps1",
             "deploy_windows_server.ps1", "build_csr.ps1", "run_extractor_v2.bat",
             "protocol_extractor_v2/Dockerfile"]
    bad = []
    for f in files:
        p = repo / f
        if p.is_file() and re.search(r"streamlit\S*\s+run\s+\S*narrator_page\.py", p.read_text(errors="ignore")):
            bad.append(f)
    assert bad == []
