import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent


def _run(tmp_path, *args):
    env = dict(os.environ)
    db = tmp_path / "pip.db"
    env.update(CSR_DB_PATH=str(db), DATABASE_URL=f"sqlite:///{db.as_posix()}",
               STORAGE_ROOT=str(tmp_path / "obj"), CSR_STORAGE_ROOT=str(tmp_path / "st"),
               PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, str(HERE / "manage_users.py"), *args], cwd=str(HERE), env=env,
                          capture_output=True, text=True, timeout=300)


def test_cli_create_admin_and_reset(tmp_path):
    r = _run(tmp_path, "create-admin", "--username", "Admin.User", "--name", "Admin User")
    assert r.returncode == 0, r.stderr
    assert "admin.user" in r.stdout and "Temporary password:" in r.stdout
    r2 = _run(tmp_path, "reset-admin", "admin.user")
    assert r2.returncode == 0 and "Temporary password:" in r2.stdout
    r3 = _run(tmp_path, "list")
    assert "admin.user" in r3.stdout and "Administrator" in r3.stdout


def test_cli_refuses_bootstrap_username(tmp_path):
    r = _run(tmp_path, "reset-admin", "admin@pip.local")
    assert r.returncode != 0 and "No account" in (r.stdout + r.stderr)


def test_cli_loads_app_database_settings_before_auth_code():
    """manage_users must import pip_bridge (which points DATABASE_URL at the app database) before
    anything imports pip_api, or it silently reads a different, empty database."""
    import ast
    tree = ast.parse((HERE / "manage_users.py").read_text(encoding="utf-8"))
    top = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
    names = [(a.name if isinstance(n, ast.Import) else n.module) for n in top
             for a in (n.names if isinstance(n, ast.Import) else [n])]
    assert "pip_bridge" in names, names
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    inner = [n for n in ast.walk(fn) if isinstance(n, ast.ImportFrom) and (n.module or "").startswith("narrator_auth")]
    assert inner, "auth imports stay inside main()"
