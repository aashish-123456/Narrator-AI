"""Bootstrap a local Keycloak realm and write .streamlit/secrets.toml.

Does not print client_secret or cookie_secret. Requires Docker.
Local dev uses http:// URLs; production_security stays incomplete until HTTPS IdP.
"""
from __future__ import annotations

import json
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SECRETS = ROOT / ".streamlit" / "secrets.toml"
KC = "http://127.0.0.1:8080"
REALM = "csr"
CLIENT = "streamlit-csr"
ROLE = "evidence_identity_reviewer"
REDIRECT = "http://127.0.0.1:8780/oauth2callback"
CONTAINER = "csr-keycloak-oidc"


def _req(method: str, url: str, *, data=None, headers=None, token=None):
    hdrs = dict(headers or {})
    if token:
        hdrs["Authorization"] = f"Bearer {token}"
    body = None
    if data is not None:
        if isinstance(data, dict):
            body = json.dumps(data).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        else:
            body = data
            hdrs.setdefault("Content-Type", "application/x-www-form-urlencoded")
    req = urllib.request.Request(url, data=body, headers=hdrs, method=method)
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read()
    return json.loads(raw.decode("utf-8")) if raw else {}


def _admin_token() -> str:
    form = urllib.parse.urlencode({
        "grant_type": "password",
        "client_id": "admin-cli",
        "username": "admin",
        "password": "admin",
    }).encode("utf-8")
    payload = _req("POST", f"{KC}/realms/master/protocol/openid-connect/token", data=form)
    return payload["access_token"]


def _wait_keycloak(timeout_s: int = 180) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{KC}/health/ready", timeout=5) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(2)
    raise TimeoutError("Keycloak did not become ready in time")


def _docker_start() -> None:
    import subprocess

    subprocess.run(["docker", "rm", "-f", CONTAINER], capture_output=True)
    subprocess.check_call([
        "docker", "run", "-d", "--name", CONTAINER,
        "-p", "8080:8080",
        "-e", "KC_BOOTSTRAP_ADMIN_USERNAME=admin",
        "-e", "KC_BOOTSTRAP_ADMIN_PASSWORD=admin",
        "quay.io/keycloak/keycloak:26.0.7", "start-dev",
    ])


def _ensure_realm(token: str) -> None:
    try:
        _req("GET", f"{KC}/admin/realms/{REALM}", token=token)
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
        _req("POST", f"{KC}/admin/realms", data={"realm": REALM, "enabled": True}, token=token)


def _ensure_role(token: str) -> None:
    try:
        _req("GET", f"{KC}/admin/realms/{REALM}/roles/{ROLE}", token=token)
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
        _req("POST", f"{KC}/admin/realms/{REALM}/roles", data={"name": ROLE}, token=token)


def _client_uuid(token: str) -> str:
    rows = _req("GET", f"{KC}/admin/realms/{REALM}/clients?clientId={CLIENT}", token=token)
    if rows:
        return rows[0]["id"]
    _req("POST", f"{KC}/admin/realms/{REALM}/clients", data={
        "clientId": CLIENT,
        "enabled": True,
        "publicClient": False,
        "standardFlowEnabled": True,
        "directAccessGrantsEnabled": True,
        "redirectUris": [REDIRECT, "http://localhost:8780/oauth2callback"],
        "webOrigins": ["+"],
        "protocol": "openid-connect",
    }, token=token)
    rows = _req("GET", f"{KC}/admin/realms/{REALM}/clients?clientId={CLIENT}", token=token)
    return rows[0]["id"]


def _client_secret(token: str, client_uuid: str) -> str:
    payload = _req("GET", f"{KC}/admin/realms/{REALM}/clients/{client_uuid}/client-secret", token=token)
    return payload["value"]


def _ensure_roles_mapper(token: str, client_uuid: str) -> None:
    mappers = _req("GET", f"{KC}/admin/realms/{REALM}/clients/{client_uuid}/protocol-mappers/models", token=token)
    if any(m.get("name") == "streamlit-roles" for m in mappers):
        return
    _req("POST", f"{KC}/admin/realms/{REALM}/clients/{client_uuid}/protocol-mappers/models", data={
        "name": "streamlit-roles",
        "protocol": "openid-connect",
        "protocolMapper": "oidc-usermodel-realm-role-mapper",
        "config": {
            "claim.name": "roles",
            "jsonType.label": "String",
            "multivalued": "true",
            "userinfo.token.claim": "true",
            "id.token.claim": "true",
            "access.token.claim": "true",
        },
    }, token=token)


def _ensure_reviewer_user(token: str) -> None:
    users = _req("GET", f"{KC}/admin/realms/{REALM}/users?username=csr.reviewer", token=token)
    if not users:
        _req("POST", f"{KC}/admin/realms/{REALM}/users", data={
            "username": "csr.reviewer",
            "enabled": True,
            "emailVerified": True,
            "firstName": "CSR",
            "lastName": "Reviewer",
        }, token=token)
        users = _req("GET", f"{KC}/admin/realms/{REALM}/users?username=csr.reviewer", token=token)
    uid = users[0]["id"]
    _req("PUT", f"{KC}/admin/realms/{REALM}/users/{uid}/reset-password", data={
        "type": "password",
        "value": "CsrReview-Local-Only-1",
        "temporary": False,
    }, token=token)
    role = _req("GET", f"{KC}/admin/realms/{REALM}/roles/{ROLE}", token=token)
    _req("POST", f"{KC}/admin/realms/{REALM}/users/{uid}/role-mappings/realm", data=[role], token=token)


def _write_secrets(client_secret: str) -> None:
    cookie = secrets.token_urlsafe(48)
    SECRETS.parent.mkdir(parents=True, exist_ok=True)
    text = f"""# Local Keycloak dev OIDC — generated by csr_oidc_local_setup.py
# Do not commit. HTTP IdP: operational for Streamlit dev; HTTPS checks stay incomplete.

[auth]
redirect_uri = "{REDIRECT}"
cookie_secret = "{cookie}"
client_id = "{CLIENT}"
client_secret = "{client_secret}"
server_metadata_url = "{KC}/realms/{REALM}/.well-known/openid-configuration"
issuer = "{KC}/realms/{REALM}"
audience = "{CLIENT}"

[auth.roles]
{ROLE} = "{ROLE}"
"""
    SECRETS.write_text(text, encoding="utf-8")


def main() -> int:
    print("Starting Keycloak container…")
    _docker_start()
    print("Waiting for Keycloak…")
    _wait_keycloak()
    token = _admin_token()
    _ensure_realm(token)
    _ensure_role(token)
    client_uuid = _client_uuid(token)
    _ensure_roles_mapper(token, client_uuid)
    secret = _client_secret(token, client_uuid)
    _ensure_reviewer_user(token)
    _write_secrets(secret)
    import csr_phase15_reviewer_authorization as phase15
    import csr_production_security as security

    auth = phase15.auth_configuration_status()
    posture = security.assess()
    print(json.dumps({
        "secrets_path": str(SECRETS),
        "operational": auth["operational"],
        "production_ready": posture["production_ready"],
        "production_reason": posture["reason"],
        "redirect_uri": REDIRECT,
        "metadata_url": f"{KC}/realms/{REALM}/.well-known/openid-configuration",
        "reviewer_username": "csr.reviewer",
        "reviewer_password": "CsrReview-Local-Only-1",
        "role": ROLE,
        "streamlit_url": "http://127.0.0.1:8780/?nav=review",
    }, indent=2))
    return 0 if auth["operational"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
