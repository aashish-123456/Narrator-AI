"""Entry points (user report 2026-12-29): the user starts the app with
`streamlit run protocol_extractor_v2\\protocol_extractor.py`. That command must give the FULL app
(sign-in routes + gate), and the page script must load pip_bridge before the sign-in code, otherwise
it fails with ModuleNotFoundError: No module named 'pip_api'."""
import ast
from pathlib import Path

V2 = Path(__file__).resolve().parents[1]


def _top_level_imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
    return names


def test_page_script_loads_pip_bridge_before_auth():
    names = _top_level_imports(V2 / "narrator_page.py")
    assert "pip_bridge" in names
    auth = [i for i, n in enumerate(names) if n.startswith("narrator_auth")]
    assert auth and names.index("pip_bridge") < auth[0]


def test_protocol_extractor_command_serves_full_app_with_sign_in():
    from streamlit.web.server.app_discovery import discover_asgi_app
    for entry in ("protocol_extractor.py", "narrator_app.py"):
        res = discover_asgi_app(V2 / entry)
        assert res.is_asgi_app, entry
        src = (V2 / entry).read_text(encoding="utf-8")
        assert '"narrator_page.py"' in src and "web.auth_routes()" in src and "web.AuthGate" in src
