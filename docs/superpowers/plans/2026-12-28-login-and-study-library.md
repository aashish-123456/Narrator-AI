# Login, User Management and Shared Study Library: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add username/password and Google (invite-only) sign-in in front of Narrator AI, plus an admin Users screen and a Study Library where admins see every file and users see their own. The CSR composer and build stay unchanged.

**Architecture:**
- A new package `protocol_extractor_v2/narrator_auth/` owns accounts, sessions, document ownership, the login HTML pages and the Starlette routes/middleware.
- A new launcher `narrator_app.py` wraps the existing page script in `st.App(routes=..., middleware=...)`, so login is real HTTP with an HttpOnly cookie.
- The Streamlit page only reads the signed-in user (`narrator_auth.context.current_user()`).
- Data lives in three new tables on the existing pip_api SQLAlchemy `Base`.

**Tech Stack:**
- Python 3.12, Streamlit 1.69 (`st.App`), Starlette 1.11, SQLAlchemy 2.0.49;
- pip_api `hash_password` / `verify_password` (PBKDF2-SHA256, 600k);
- Authlib 1.9.1 (Google OIDC, already installed);
- pytest; Playwright plugin for the browser check.

**Spec:** `docs/superpowers/specs/2026-12-28-login-and-study-library-design.md` (read it with this plan)

## Global Constraints

- **D6:** do NOT edit any of these files:
  - `csr_composer_export.py`, `csr_export.py`, `csr_assembly.py`, `csr_builder.py`, `csr_figures.py`, `csr_synopsis.py`, `csr_speed.py`;
  - `csr_ui_jobs.py`, except the one revert in Task 7;
  - the composer/build parts of `pdf_extractor_ui.py` (`_csr`, `_csr_*` worker functions).
- **No new pip dependencies.** Use Starlette, Authlib and SQLAlchemy as installed.
- **No columns added to existing tables.** New data goes only in the new tables `app_accounts`, `app_sessions` and `document_owners`.
- **Cookie:**
  - name `narrator_session`, with `HttpOnly; SameSite=Lax; Path=/`;
  - add `Secure` when the request scheme or `X-Forwarded-Proto` is `https`.
- **Session lifetime:** 12 h without "keep me signed in". With it: 30 days, sliding.
- **Passwords:** minimum 10 characters. Temporary passwords use the format `word-word-1234` (two lowercase words + 4 digits, as in the mockup).
- **Limiter:** 5 failed attempts per username AND per IP within 900 s, then HTTP 429. Message: "Sign-in paused, try again in N minutes".
- **Unknown Google email message (exact):** "This Google account hasn't been added to Narrator AI. Ask your administrator."
- **Roles:**
  - Administrator = `Role.ADMIN` or `Role.OWNER`;
  - User = `Role.OPERATOR`;
  - new accounts default to User.
- **Admins:** there must always be at least one active administrator.
- **Bootstrap user:** `admin@pip.local` never gets an `app_accounts` row, so it can never sign in.
- **Google settings:**
  - credentials: env `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`. When either is missing, the Google button is hidden;
  - domain setting: `Organization.settings["google_allowed_domain"]`. Empty means invite-only (the default).
- **Look:** follows the mockups in `~/Downloads/Narrator_AI_*_mockup.png`:
  - colors `--navy:#14164a --indigo:#4f46e5 --violet:#7c5cf0 --cyan:#22c3e6`;
  - font `"Segoe UI Variable Text","Segoe UI",system-ui`.
- **User-facing copy:** sentence case. No ALL-CAPS labels.
- **Commits:** commit only after the user has OK'd committing in this session.
- **Branch:** work on `feature/login-study-library`, never `main`.
- **Test interpreter:**
  - Python: `C:/Users/aashish/AppData/Roaming/uv/python/cpython-3.12-windows-x86_64-none/python.exe`;
  - `PYTHONPATH="C:/Users/aashish/Downloads/AI-Tool-Stack/venv/Lib/site-packages;.;C:/Users/aashish/Downloads/AI-Tool-Stack/pip-platform/apps/api"`;
  - run from `protocol_extractor_v2/`, with `CSR_SNAPSHOT_FILL_INPUTS=0`.
  - Below, `$PYTEST` means `$PY -m pytest -p no:cacheprovider -q` with that environment.
- **Never run `tests/tests_regression.py` while a Word export is running.** Its preflight kills invisible Word.

## Review Focus

1. **Username case and whitespace.** `" Priya.Sharma "` must sign in as `priya.sharma`, and creating a duplicate that differs only in case must be refused. Test in Task 2.
2. **Signing out while a CSR build runs.** Logout or session revoke must not touch the background job pool (`csr_ui_jobs._JOBS`, `_POOL`); the build keeps running. Test in Task 3.
3. **HTTPS behind a proxy.** On Render/HF, TLS ends at the proxy (`X-Forwarded-Proto: https`, scheme `http`), and the cookie must still carry `Secure`. Test in Task 5.
4. **Same file uploaded by two users.** The second upload must reuse the extraction and add exactly one owner row. A repeat upload must not duplicate it. Test in Task 4.
5. **Google email case.** `Priya@Company.com` from Google must match an invited `priya@company.com`, and `email_verified=false` is rejected. Test in Task 6.

---

### Task 0: Branch

- [ ] **Step 1:** In `C:/Users/aashish/Downloads/AI-Tool-Stack`, run `git checkout -b feature/login-study-library`. Expected: "Switched to a new branch". The working tree's existing uncommitted changes come along.
- [ ] **Step 2: Record the D6 baseline.** Run `git diff -- <the D6 file list from Global Constraints> | sha256sum`, then `git diff --stat` on the same files. Save both to the scratchpad as `d6_baseline.txt`. Task 7 Step 5 and Task 9 Step 3 re-run the same commands, and the hash must be identical.

### Task 1: Tables (`narrator_auth/models.py`)

**Files:**
- Create: `protocol_extractor_v2/narrator_auth/__init__.py`, `protocol_extractor_v2/narrator_auth/models.py`
- Test: `protocol_extractor_v2/tests/test_auth_models.py`
- Test helper: `protocol_extractor_v2/tests/auth_db.py`

**Interfaces:**
- Produces, from `narrator_auth.models`, all on `pip_api.db.base.Base`:
  - `AppAccount`, table `app_accounts`: `user_id` (UUID FK `users.id`, unique), `username` (str 80, unique), `google_email` (str 255, nullable, unique), `must_change_password` (bool, default False), `created_by` (UUID, nullable), `created_at` (datetime), `disabled_reason` (str 200, nullable).
  - `AppSession`, table `app_sessions`: `id` (UUID PK), `token_hash` (str 64, unique, indexed), `user_id` (UUID FK), `created_at`, `last_seen_at`, `expires_at`, `remember` (bool), `ip` (str 64, nullable), `user_agent` (str 300, nullable), `revoked_at` (nullable).
  - `DocumentOwner`, table `document_owners`: `document_id` (UUID FK `documents.id`), `user_id` (UUID FK `users.id`), `added_at`, `via` (str 10: `upload` | `reuse` | `admin`). Unique on `(document_id, user_id)`.
- Produces, from `tests/auth_db.py`: `make_db() -> sqlalchemy.orm.Session`, an in-memory SQLite engine with `Base.metadata.create_all` (pip_api models + these), plus one `Organization(slug="default")`.

- [ ] **Step 1: Write the failing test** `test_tables_created_and_unique`:
  - `make_db()` creates all three tables;
  - inserting two `DocumentOwner` rows with the same `(document_id, user_id)` raises `IntegrityError`.
- [ ] **Step 2:** `$PYTEST tests/test_auth_models.py`. Expected: FAIL (`ModuleNotFoundError: narrator_auth`).
- [ ] **Step 3:** Implement the models. Import `Base`, `PK` and `_now` from pip_api (`pip_api.db.models` exposes `PK`/`_now`) so ids and timestamps match the existing tables. `narrator_auth/__init__.py` imports `models`, so the tables register with `Base` before `init_db()`.
- [ ] **Step 4:** Run the test again. Expected: PASS.
- [ ] **Step 5: Commit.** `feat(auth): app_accounts, app_sessions, document_owners tables`

### Task 2: Accounts (`narrator_auth/accounts.py`)

**Files:**
- Create: `protocol_extractor_v2/narrator_auth/accounts.py`, `protocol_extractor_v2/narrator_auth/limiter.py`
- Test: `protocol_extractor_v2/tests/test_auth_accounts.py`

**Interfaces:**
- Consumes: Task 1 models; `pip_api.core.security.hash_password` / `verify_password`; `pip_api.db.models.User`, `Role`, `Organization`.
- Produces, in `accounts.py`:
  - `normalize_username(s: str) -> str` (strip + lowercase; allowed characters `[a-z0-9._-]`, 3–80 long; else `ValueError`);
  - `generate_temp_password() -> str` (`word-word-1234`);
  - `create_account(db, *, full_name: str, username: str, password: str, role: Role = Role.OPERATOR, google_email: str | None = None, must_change: bool = True, created_by=None) -> AppAccount`;
  - `authenticate(db, username: str, password: str) -> User | None` (None for unknown, wrong password, inactive, or no account row);
  - `set_password(db, user_id, new_password: str, *, must_change: bool = False) -> None`;
  - `reset_password(db, user_id, *, actor_id) -> str` (returns the temporary password, sets must_change, revokes the user's sessions via Task 3);
  - `set_active(db, user_id, active: bool, *, actor_id) -> None`;
  - `set_role(db, user_id, role: Role, *, actor_id) -> None`;
  - `is_admin(user: User) -> bool`;
  - `active_admin_count(db) -> int`;
  - `list_accounts(db) -> list[dict]` (keys: `user_id`, `full_name`, `username`, `role`, `is_admin`, `status` in `"active" | "password_due" | "off"`, `last_sign_in`, `files`, `google_email`);
  - `account_for_google_email(db, email: str) -> AppAccount | None`;
  - `get_google_domain(db) -> str` and `set_google_domain(db, domain: str, *, actor_id) -> None`;
  - `class LastAdminError(ValueError)`.
- Produces, in `limiter.py`: `LoginLimiter(max_failures=5, window_s=900)` with methods `blocked(keys: list[str]) -> int` (seconds remaining, 0 when free), `failed(keys)` and `reset(keys)`.
- Every state change calls `pip_api.core.audit.record`, with `actor_id` and an action (`account.create`, `account.reset_password`, `account.set_active`, `account.set_role`, `org.google_domain`).

- [ ] **Step 1: Write the failing tests:**
  - `test_create_and_authenticate_normalizes_username`: create `" Priya.Sharma "`; `authenticate(db, "PRIYA.sharma", pw)` returns the user.
  - `test_duplicate_username_case_insensitive_refused`: raises `ValueError`.
  - `test_password_min_length`: a 9-character password raises `ValueError`.
  - `test_temp_password_format`: matches `^[a-z]+-[a-z]+-\d{4}$`.
  - `test_bootstrap_admin_cannot_authenticate`: `authenticate(db, "admin@pip.local", "ChangeMe!123")` is None.
  - `test_inactive_cannot_authenticate`.
  - `test_last_admin_protection`:
    - with one active admin, `set_role(admin, Role.OPERATOR)` and `set_active(admin, False)` raise `LastAdminError`;
    - with two admins, switching one off is allowed, and then switching off the other raises.
  - `test_reset_password_sets_must_change_and_returns_temp`.
  - `test_limiter_blocks_after_5_and_resets`: 5 `failed()` calls make `blocked()` greater than 0; after `reset()`, it is 0.
  - `test_google_domain_setting_roundtrip`: the default is `""`.
- [ ] **Step 2:** `$PYTEST tests/test_auth_accounts.py`. Expected: FAIL (import error).
- [ ] **Step 3:** Implement. `list_accounts` computes `files` from a count of `DocumentOwner` rows (`via != 'admin'`).
- [ ] **Step 4:** Run the tests. Expected: all PASS.
- [ ] **Step 5: Commit.** `feat(auth): accounts, roles, temp passwords, limiter`

### Task 3: Sessions (`narrator_auth/sessions.py`)

**Files:**
- Create: `protocol_extractor_v2/narrator_auth/sessions.py`
- Test: `protocol_extractor_v2/tests/test_auth_sessions.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) SessionUser(user_id: uuid.UUID, username: str, display_name: str, is_admin: bool, must_change_password: bool)`;
  - `create_session(db, user_id, *, remember: bool, ip: str | None, user_agent: str | None) -> str`. It returns the raw token (`secrets.token_urlsafe(32)`) and stores only `sha256(token)`;
  - `resolve(db, token: str | None, *, now: datetime | None = None) -> SessionUser | None`:
    - returns None if the session is missing, revoked, expired, the user is inactive, or the account row is missing;
    - for remembered sessions, slides `expires_at` to now + 30 d at most once a minute;
  - `revoke(db, token: str) -> None` and `revoke_all(db, user_id) -> int`;
  - constants `SESSION_HOURS = 12`, `REMEMBER_DAYS = 30`, `COOKIE_NAME = "narrator_session"`.

- [ ] **Step 1: Write the failing tests:**
  - `test_create_resolve_roundtrip`;
  - `test_token_not_stored_in_plain` (the stored hash differs from the token);
  - `test_expired_session_rejected`: `now` is 12 h + 1 s later for a non-remember session;
  - `test_remember_slides_expiry`;
  - `test_revoke_and_revoke_all`;
  - `test_deactivated_user_session_rejected`;
  - `test_revoke_does_not_touch_build_jobs`: import `csr_ui_jobs`, snapshot `id(csr_ui_jobs._JOBS)` and its length, call `revoke_all`, and assert both are unchanged (Review Focus 2).
- [ ] **Step 2:** `$PYTEST tests/test_auth_sessions.py`. Expected: FAIL.
- [ ] **Step 3:** Implement. `accounts.reset_password` and `set_active(False)` call `revoke_all`.
- [ ] **Step 4:** Run `$PYTEST tests/test_auth_sessions.py tests/test_auth_accounts.py`. Expected: PASS.
- [ ] **Step 5: Commit.** `feat(auth): DB-backed sessions`

### Task 4: Document ownership and shared extraction (`narrator_auth/ownership.py` + `pip_bridge.py`)

**Files:**
- Create: `protocol_extractor_v2/narrator_auth/ownership.py`
- Modify: `protocol_extractor_v2/pip_bridge.py`. Remove the `_tenant_key` / `_tenant_org_user` / `_tenant_doc` block (~lines 244–295) and its 4 call sites: `extract_pdf` org lookup ~1970, `list_library` ~2368, `load_document` ~2413, `review_region` ~2484/2496.
- Test: `protocol_extractor_v2/tests/test_auth_ownership.py`

**Interfaces:**
- Consumes: `narrator_auth.context.current_user() -> SessionUser | None` (Task 7). In this task, import it lazily and treat `None` as "no filtering, local tool use", so existing callers and tests keep working.
- Produces, in `ownership.py`:
  - `add_owner(db, document_id, user_id, via: str) -> bool` (idempotent; True if a row was added);
  - `visible_document_ids(db, user: SessionUser) -> set[uuid.UUID] | None` (None means all, for admins);
  - `can_open(db, document_id, user: SessionUser | None) -> bool`;
  - `backfill_bootstrap_documents(db) -> int`: for every document whose owners are empty or only the bootstrap user, add `via="admin"` rows for each active admin;
  - `owners_by_document(db, ids) -> dict[uuid.UUID, list[str]]` (usernames, uploader first);
  - `change_owner(db, document_id, new_user_id, *, actor_id) -> None`.
- `pip_bridge` changes:
  - the org is always `Organization.slug == "default"` again;
  - `extract_pdf` calls `add_owner(..., via="upload")` for a new document, and `add_owner(..., via="reuse")` on the existing cache-reuse return path;
  - `list_library()` keeps its current dict keys, adds `uploaded_by: str` and `owners: list[str]`, and filters by `visible_document_ids`;
  - `load_document` and `review_region` raise `LookupError("Document not found")` when `can_open` is False;
  - the review audit `actor_label` comes from `current_user().username` (or `"local user"` when None).

- [ ] **Step 1: Write the failing tests:**
  - `test_reuse_adds_single_owner`: same `file_hash`; user B "uploads"; `add_owner` returns True; repeating it returns False; the owner count is 2 (Review Focus 4).
  - `test_admin_sees_all_user_sees_own`.
  - `test_can_open_refuses_foreign_document`.
  - `test_backfill_bootstrap_documents_gives_admins_access`.
  - `test_change_owner_moves_upload_row`.
- [ ] **Step 2:** `$PYTEST tests/test_auth_ownership.py`. Expected: FAIL.
- [ ] **Step 3:** Implement `ownership.py`, then edit `pip_bridge.py` as described.
- [ ] **Step 4:** `$PYTEST tests/test_auth_ownership.py tests/tests_regression.py`. Expected: ownership tests PASS and regression 146 passed (no Word export running).
- [ ] **Step 5: Commit.** `feat(auth): shared extraction with document owners`

### Task 5: Login pages, routes and gate (`narrator_auth/pages.py`, `narrator_auth/web.py`)

**Files:**
- Create:
  - `protocol_extractor_v2/narrator_auth/pages.py` (HTML strings);
  - `protocol_extractor_v2/narrator_auth/static/login.css`;
  - `protocol_extractor_v2/narrator_auth/web.py` (routes + middleware).
- Copy: `assets/narrator_logo.png`, served at `/auth/static/logo.png`.
- Test: `protocol_extractor_v2/tests/test_auth_web.py` (Starlette `TestClient` on `Starlette(routes=auth_routes(), middleware=[...])` with a stub downstream app).

**Interfaces:**
- Consumes: Tasks 2, 3 and 6 (Task 6's `google.enabled()` and its two routes are registered here; until Task 6 lands, `enabled()` returns False).
- Produces, in `web.py`:
  - `auth_routes() -> list[starlette.routing.BaseRoute]`:
    - `GET/POST /login`;
    - `GET/POST /setup`;
    - `GET/POST /change-password`;
    - `POST /logout`;
    - `GET /auth/google`, `GET /auth/google/callback`;
    - `Mount("/auth/static", StaticFiles(...))`.
  - `class AuthGate` (pure ASGI middleware; not `BaseHTTPMiddleware`, so websockets pass through it):
    - public paths: `/login`, `/setup`, `/change-password`, `/logout`, `/auth/`, `/_stcore/health`;
    - other `http` requests without a valid session get a 302 to `/login`;
    - a valid session with `must_change_password` gets a 302 to `/change-password`;
    - a `websocket` without a valid session is closed with code 4401.
  - `setup_code() -> str`: generated once per process and printed as `[auth] First-run setup code: XXXX-XXXX`, only while no administrator exists.
  - CSRF: login, setup and change-password forms carry a hidden `csrf` field. Its value is the HMAC of a per-process secret plus a `narrator_csrf` cookie value (double submit).
- `pages.py` reproduces `Narrator_AI_login_mockup.png`:
  - a left story panel and a right form;
  - the "Continue with Google" button only when `google.enabled()`;
  - error lines in the form;
  - `/setup` and `/change-password` use the same right-panel form styling.

- [ ] **Step 1: Write the failing tests:**
  - `test_unauthenticated_page_redirects_to_login` (302, `Location: /login`).
  - `test_login_sets_httponly_cookie_and_redirects`: the cookie header contains `HttpOnly`, `SameSite=Lax`, `Path=/`, and no `Secure` over http.
  - `test_secure_flag_behind_https_proxy`: header `X-Forwarded-Proto: https` gives a cookie with `Secure` (Review Focus 3).
  - `test_wrong_password_generic_error_and_429_after_5`: the error text is the same for an unknown user and a wrong password; the 6th try is 429 and contains "Sign-in paused".
  - `test_csrf_required`: POST without `csrf` returns 400.
  - `test_must_change_password_forced`.
  - `test_logout_revokes_session`: afterwards the old cookie gives a 302 to `/login`.
  - `test_websocket_without_session_closed_4401`.
  - `test_setup_only_when_no_admin_and_requires_code`: wrong code is refused; right code creates the admin; afterwards `/setup` gives a 302 to `/login`.
  - `test_google_button_hidden_without_credentials`.
- [ ] **Step 2:** `$PYTEST tests/test_auth_web.py`. Expected: FAIL.
- [ ] **Step 3:** Implement the pages and the web module. The session DB comes from `pip_api.db.base.session_scope`. Make `init_db()` run once in `auth_routes()` so the tables exist.
- [ ] **Step 4:** Run the tests. Expected: all PASS.
- [ ] **Step 5:** Render `/login` and save a screenshot to compare with the mockup: Edge headless `--screenshot` against a running `narrator_app.py` from Task 8, or the Playwright plugin. Expected: visually matches the mockup layout and colors.
- [ ] **Step 6: Commit.** `feat(auth): login/setup/change-password pages, cookie sessions, gate`

### Task 6: Google sign-in (`narrator_auth/google.py`)

**Files:**
- Create: `protocol_extractor_v2/narrator_auth/google.py`
- Test: `protocol_extractor_v2/tests/test_auth_google.py`

**Interfaces:**
- Produces:
  - `enabled() -> bool` (both env vars set);
  - `start(request) -> RedirectResponse`. It uses Authlib `AsyncOAuth2Client` against `https://accounts.google.com/.well-known/openid-configuration`, with scopes `openid email profile`, `state` + `nonce` + PKCE S256. These are kept in a short-lived signed cookie `narrator_oauth`, max-age 600.
  - `callback(request) -> Response`:
    - verifies `state`, exchanges the code, and validates the ID token (issuer `https://accounts.google.com`, audience equal to the client ID, nonce);
    - requires `email_verified`;
    - lowercases the email;
    - looks it up with `accounts.account_for_google_email`;
    - in domain mode, creates a User account for a verified email at the allowed domain (`username` = the email's local part, made unique with a number suffix; `must_change=False`; random password);
    - otherwise renders the login page with the exact unknown-email message;
    - on success: `sessions.create_session(remember=True)`, then the cookie, then 303 to `/`.
  - `verify_identity(claims: dict, *, client_id: str, nonce: str) -> str`. It returns the lowercased email or raises `ValueError`. Unit tests use it directly.
- Redirect URI = `{scheme}://{host}/auth/google/callback`, honouring `X-Forwarded-Proto` / `X-Forwarded-Host`.

- [ ] **Step 1: Write the failing tests** (no network; claims are built by hand):
  - `test_verify_identity_ok_lowercases`: `Priya@Company.com` becomes `priya@company.com` (Review Focus 5).
  - `test_verify_identity_rejects_unverified_email`.
  - `test_verify_identity_rejects_wrong_audience_issuer_nonce`.
  - `test_callback_invite_only_unknown_email_message` (monkeypatch the token exchange to return claims). The page contains "This Google account hasn't been added to Narrator AI. Ask your administrator."
  - `test_callback_invited_email_signs_in`.
  - `test_callback_domain_mode_creates_user_role`.
- [ ] **Step 2:** `$PYTEST tests/test_auth_google.py`. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run `$PYTEST tests/test_auth_google.py tests/test_auth_web.py`. Expected: PASS.
- [ ] **Step 5: Commit.** `feat(auth): Google sign-in (invite-only, optional domain)`

### Task 7: Streamlit side: user context, Users screen and Study Library

**Files:**
- Create:
  - `protocol_extractor_v2/narrator_auth/context.py`;
  - `protocol_extractor_v2/narrator_auth/users_view.py` (Users screen);
  - `protocol_extractor_v2/narrator_auth/library_view.py` (library table + filters).
- Modify `protocol_extractor_v2/pdf_extractor_ui.py`, ONLY:
  - `NAV`: add `("users", "Users", "shield")`, shown to admins only;
  - the router `if active == ...` chain: add `elif active == "users": users_view.render()`;
  - `_library_view()`: replace the "Saved extractions" card grid with `library_view.render(rows)`; keep the "Open in this session" and "Extraction jobs" blocks;
  - `_sidebar`: the signed-in user box (initials, name, role, "Sign out" button posting to `/logout`).
- Modify `protocol_extractor_v2/app_security.py`: delete `require_login`, `_auth_configured`, `login_required` and `_allowed`, and make `current_user_id`/`current_user_label` delegate to `context.current_user()`. Keep `esc` and `apply_deployment_defaults`.
- Modify `protocol_extractor_v2/protocol_extractor.py`: replace `app_security.require_login()` with `app_security.apply_deployment_defaults()`.
- Modify `protocol_extractor_v2/csr_ui_jobs.py`: REVERT the `owner` field, `_owner()` and the owner check in `get_job` (back to `return _JOBS.get(job_id)`). This is the only allowed edit there.
- Delete: `deploy/render_streamlit_secrets.py`.
- Test: `protocol_extractor_v2/tests/test_auth_ui.py` (Streamlit `AppTest`).

**Interfaces:**
- Consumes: Tasks 2–4.
- Produces, in `context.py`:
  - `current_user() -> SessionUser | None`. It reads `st.context.cookies.get("narrator_session")` and resolves it with Task 3's `resolve` inside `session_scope()`, cached per script run in `st.session_state["_auth_user"]` keyed by the token hash. It returns None outside a Streamlit run.
  - `require_user() -> SessionUser`. When there is no user it shows "You're signed out. Sign in again." with a link to `/login`, then `st.stop()`.
- `users_view.render()` matches `Narrator_AI_users_mockup.png`:
  - the table;
  - the Manage menu with Reset password, Switch off/on, Change role, Sign out everywhere;
  - the "Add a user" form;
  - the one-time temporary-password panel with Copy, shown once and then cleared from `session_state`;
  - the "Google sign-in" setting ("Invite-only" or "Anyone at domain").
  - Non-admins get "Only administrators can manage users."
- `library_view.render(rows: list[dict])` matches `Narrator_AI_library_mockup.png`:
  - tiles: Documents, Studies (distinct `protocol_number`), Pages waiting for review (sum of `review_count`);
  - admins only: the "Everyone's files | My files" switch, the "Uploaded by" select and the info line "You see files from all N users because you're an administrator. Other users see only the files they uploaded.";
  - Type select and search;
  - a table with an Open button that sets `?open=<id>` exactly as the cards do today;
  - admins: a "Change owner…" action.
  - All interpolated values go through `pdf_extractor_ui._safe_md` / `_esc`.

- [ ] **Step 1: Write the failing tests** (`AppTest` with `current_user` monkeypatched):
  - `test_users_nav_only_for_admin`.
  - `test_non_admin_sees_only_own_rows_no_switch`.
  - `test_admin_sees_all_with_uploaded_by_column`.
  - `test_add_user_shows_temp_password_once`.
  - `test_signed_out_stops_page`.
- [ ] **Step 2:** `$PYTEST tests/test_auth_ui.py`. Expected: FAIL.
- [ ] **Step 3:** Implement the three modules and the listed edits.
- [ ] **Step 4:** Run `$PYTEST tests/test_auth_ui.py tests/tests_regression.py`. Expected: PASS, regression 146 passed.
- [ ] **Step 5: D6 check.** Re-run the Task 0 Step 2 commands. Expected: the `sha256sum` equals the hash in `d6_baseline.txt`, so no D6 file has been touched by this plan.
- [ ] **Step 6: Commit.** `feat(auth): Users screen, Study Library ownership view, user box`

### Task 8: Launcher, recovery CLI and deploy wiring

**Files:**
- Create:
  - `protocol_extractor_v2/narrator_app.py`, which builds `app = st.App("protocol_extractor.py", routes=narrator_auth.web.auth_routes(), middleware=[Middleware(narrator_auth.web.AuthGate)])`;
  - `protocol_extractor_v2/manage_users.py` (argparse).
- Modify:
  - `protocol_extractor_v2/run_v2.cmd` and the other `run_v2_*.cmd`: replace `protocol_extractor.py` with `narrator_app.py` in the `streamlit run` line only;
  - `render.yaml` (frontend `dockerCommand`): drop `python deploy/render_streamlit_secrets.py &&` and use `narrator_app.py`;
  - `Dockerfile.hf` (frontend `command`): the same.
  - Remove the OIDC comments from both, and add `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` as optional `sync: false` entries in render.yaml.
- Modify `.env.example`: add `GOOGLE_CLIENT_ID=` and `GOOGLE_CLIENT_SECRET=`, with the note "optional, enables Continue with Google; redirect URI http://localhost:8501/auth/google/callback".
- Test: `protocol_extractor_v2/tests/test_auth_cli.py`.

**Interfaces:**
- `manage_users.py` has these subcommands:
  - `create-admin --username U --name N`: prints the temp password;
  - `reset-admin U`: prints the temp password, sets must_change and revokes sessions;
  - `list`.
  - It uses Tasks 2–3 against the real DB via `pip_bridge._ensure_db()` and `session_scope`.

- [ ] **Step 1: Write the failing tests:** `test_cli_create_admin_and_reset` and `test_cli_refuses_bootstrap_username`. Run them with `subprocess` and a temp `CSR_DB_PATH` / `DATABASE_URL`.
- [ ] **Step 2:** `$PYTEST tests/test_auth_cli.py`. Expected: FAIL.
- [ ] **Step 3:** Implement the CLI, the launcher and the script/deploy edits.
- [ ] **Step 4:** Run `$PYTEST tests/test_auth_cli.py`. Expected: PASS.
- [ ] **Step 5: Builder-note check (spec 6.11).**
  - Stop the running app (only the PID listening on 8501, started by us) and start `narrator_app.py` with the same command the app uses: `venv/Scripts/python.exe venv/Scripts/streamlit.exe run protocol_extractor_v2/narrator_app.py --server.headless true`.
  - Expected:
    - the console prints `[auth] First-run setup code: ...`;
    - `curl -s -o /dev/null -w "%{http_code}" http://localhost:8501/` gives `302`;
    - `/login` gives `200`;
    - `/_stcore/health` gives `200`.
- [ ] **Step 6: Commit.** `feat(auth): st.App launcher, manage_users CLI, deploy wiring`

### Task 9: End-to-end browser check and no-change proof

**Files:** none new. Test artefacts go to the session scratchpad.

- [ ] **Step 1: Playwright plugin walkthrough** against `http://localhost:8501`:
  - `/` redirects to `/setup`;
  - entering the console code creates admin `admin.user`;
  - you land on the tool;
  - reload, click every sidebar link, and open a new tab on `/?nav=library`: still signed in;
  - on the Users screen, add `priya.sharma` (User), copy the temp password, and sign out;
  - sign in as priya: forced to `/change-password`, then the library shows only her files;
  - as admin, switch priya off: her open tab is redirected to `/login` on its next request.
  - Expected: each step behaves as described. Take screenshots of `/login`, `/setup`, `/change-password`, Users and Study Library.
- [ ] **Step 2: Shared extraction.**
  - As priya, upload a PDF that already exists in the library.
  - Expected: it completes in seconds (no extraction rerun), and the admin library shows owners "priya.sharma" plus the original uploader.
- [ ] **Step 3: No-change proof (D6).**
  - Run the full `$PYTEST tests/tests_regression.py`. Expected: 146 passed.
  - Re-run the Task 0 Step 2 hash. Expected: identical to `d6_baseline.txt`.
  - Build one CSR on a small already-extracted study as a signed-in user. Expected: the export completes, and its heading list (python-docx Heading 1 texts) equals the list from a build of the same inputs before this branch.
- [ ] **Step 4: Update memory.** Update memory `v2-security-review-fixes.md` with the new login architecture. Note that `narrator_app.py` is now the entry point and `manage_users.py` is the recovery path.
- [ ] **Step 5: Commit.** `test(auth): end-to-end login and library verification`
