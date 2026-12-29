"""Deployment safety (2026-12-29): module-level error handlers in pip_bridge called `swallow` before
it was imported (import was ~1,600 lines later). If a guarded start-up step failed on a server the
handler itself raised NameError and the whole app failed to start."""
import ast
from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / "pip_bridge.py").read_text(encoding="utf-8")


def _first_line(pred) -> int:
    for node in ast.walk(ast.parse(SRC)):
        if pred(node):
            return node.lineno
    return 10 ** 9


def test_swallow_imported_before_first_use():
    imported = _first_line(lambda n: isinstance(n, ast.ImportFrom) and n.module == "csr_exc"
                           and any(a.name == "swallow" for a in n.names))
    used = _first_line(lambda n: isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                       and n.func.id == "swallow")
    assert imported < used, f"swallow used on line {used} but imported on line {imported}"
