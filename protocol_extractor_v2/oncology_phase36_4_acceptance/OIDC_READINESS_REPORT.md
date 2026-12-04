# OIDC readiness

End-to-end OIDC: **BLOCKED**.

Mechanism: Streamlit `st.login` / `st.user` with Authlib. Secret values are not included.

- Authlib installed: True
- Redirect URI state: absent
- Required role: `evidence_identity_reviewer`
- Issuer validation: NOT_CONFIGURED
- Audience validation: NOT_CONFIGURED
- Token expiry: principal_from_claims rejects expired exp
- Typed reviewer name: rejected
- CSRF/state/nonce: provided by Streamlit OIDC when configured; not exercised
- Logout: not exercised

Setting presence:

- `redirect_uri`: absent
- `cookie_secret`: absent
- `client_id`: absent
- `client_secret`: absent
- `server_metadata_url`: absent

Missing configuration blocks production decisions. Isolated claim-set tests in earlier phases do not make this deployment operational.
