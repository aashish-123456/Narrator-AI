# Phase 16 reconnaissance

Python 3.12.13. Streamlit 1.56.0 exposes `st.login`, `st.user`, and `st.logout`. The installed Streamlit source documents Authlib >= 1.3.2 for that API. Authlib 1.9.1 is installed and pinned in `requirements.txt`. There is no dependency lockfile.

No deployment file names an OIDC provider for this application. `pip-platform/infra/docker-compose.yml` configures Postgres, Redis, RabbitMQ, and MinIO. It does not register an identity provider. No `.streamlit/secrets.toml` exists. Client credentials and a cookie secret were not invented.

`.gitignore` ignores `.streamlit/secrets.toml`. `persist_mapping` remains the enforcement point. Production submissions stay disabled because the required OIDC settings are absent and no provider emits the `evidence_identity_reviewer` role.

The isolated preview route is `?nav=review&preview=identity-queue`. It was not opened in a browser. Phase 16 is BLOCKED.
