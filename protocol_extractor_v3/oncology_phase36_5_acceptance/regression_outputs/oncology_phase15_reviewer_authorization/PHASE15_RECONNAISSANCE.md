# Phase 15 reconnaissance

The Review screen is `pdf_extractor_ui._review_view`. Until this phase, `nav=review` with no loaded extraction fell through to `_need_document` before the identity queue could render. Opening a study there calls `extract_pdf` through Intake or the Study Library.

The evidence registry is `EvidenceStore.save_registry`, which deletes and replaces package rows. Phase 15 does not call it.

`study_package_gate.make_confirmation` stores `accepted_by_user` as a boolean bound to a document hash. It does not carry an OIDC subject and it does not change an evidence row.

Streamlit 1.56 exposes `st.login`, `st.user`, and `st.logout` for OpenID Connect. There is no `.streamlit/secrets.toml` `[auth]` section, and Authlib is not installed. Streamlit also does not check token `exp` by itself.

Phase 14 already separates mapping from identity and refuses promotion because no table-level rule exists. The smallest safe path is to enforce `evidence_identity_reviewer` on a verified OIDC claim set at `persist_mapping`, to render the saved queue through `?nav=review&preview=identity-queue` without extraction, and to leave both mapping persistence and identity promotion disabled until that OIDC configuration exists.
