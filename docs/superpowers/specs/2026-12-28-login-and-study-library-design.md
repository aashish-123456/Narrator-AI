# Narrator AI: login, user management and shared Study Library

- **Date:** 2026-12-28
- **Status:** design, awaiting approval
- **Mockups:** `~/Downloads/Narrator_AI_login_mockup.png`, `Narrator_AI_library_mockup.png`, `Narrator_AI_users_mockup.png`

## 1. Why

Several people at one company will use the same Narrator AI install (the laptop copy and the hosted copies).

- Each person needs their own sign-in.
- An administrator creates and manages the accounts.
- Administrators see every file in the Study Library. Everyone else sees only their own files.
- The sign-in should feel like any other web app: sign in once and stay signed in across reloads and tabs.

## 2. Decisions made by the user

| # | Decision |
|---|---|
| D1 | Username + password accounts, created by an administrator. |
| D2 | **Also** "Continue with Google". |
| D3 | Google sign-in is **invite-only** for now: only emails an admin has added. Admins can switch to "anyone at company domain X" later, from the Users screen, with no code change. |
| D4 | The login screen applies **everywhere, including the laptop copy**. |
| D5 | One company = one shared space. If a document was already extracted (same file bytes), **reuse that extraction** for the next uploader instead of extracting again. |
| D6 | **No changes to the CSR composer or the CSR build/export processes.** |
| D7 | The look follows the three mockups (navy/indigo/violet/cyan from the logo; Segoe UI Variable). |

## 3. Goals, non-goals and anti-goals

**Goals**

- Login page with username/password and Google.
- Secure, persistent sessions that survive Streamlit's full-page sidebar reloads.
- A Users screen for admins: add, reset password, switch off/on, change role, Google domain setting.
- Study Library with per-user visibility (admins see all), an "Uploaded by" column, and reuse of shared extractions.

**Non-goals**

- Self-service sign-up or "forgot password" emails. Admins reset passwords.
- Microsoft or other identity providers. The design leaves room for them.
- A "CSRs built this month" count. That would require touching the CSR build (D6), so the tile is dropped.

**Anti-goals** (failure even if it "works")

- Any change to composer or CSR build output or behaviour.
- Users locked out of the laptop copy with no recovery.
- The public default admin account (`admin@pip.local` / `ChangeMe!123`) being usable to sign in.
- Sign-in lost on every sidebar click.

## 4. Constraints found in the code

- **Full-page reloads lose session state.** The sidebar navigates with real `?nav=` links, which reload the page, so `st.session_state` cannot hold the login. A server-set cookie is required.
- **Streamlit 1.69 (installed) has `st.App`.** It accepts custom Starlette `routes` and `middleware`. This was verified on the installed copy and is what allows real HTTP login pages and `Set-Cookie`.
- **`st.login` (Streamlit's built-in OIDC) is not used.** It supports Google but not passwords, and users report its sign-in being lost on reload since the Starlette migration (≥1.57).
- **No database migrations.** `Base.metadata.create_all()` creates missing *tables* but never adds *columns*. New data therefore goes in **new tables**. The org's existing `Organization.settings` JSON column holds the Google domain setting.
- **Existing building blocks** (pip_api):
  - the `User` table with roles (owner > admin > operator > annotator > viewer);
  - PBKDF2-SHA256 password hashing (600k iterations, constant-time verify);
  - the audit log;
  - the in-memory failed-login limiter pattern (5 per 15 minutes);
  - Authlib 1.9.1, already installed.
- **`Document.uploaded_by`** already exists. Today it is always the bootstrap admin.
- **Existing extraction de-dupe** is by `(org_id, file_hash)` in `pip_bridge.extract_pdf` (cache reuse).
- **No admin lockout:** at least one active administrator must always exist (the same rule as the API fix M4).

## 5. Approaches considered

| | Approach | Trade-off | Outcome |
|---|---|---|---|
| A | Existing users table + DB-backed sessions + an HttpOnly cookie set by our own HTTP routes (`st.App`). Google via Authlib on the same routes. | One identity system for both sign-in methods. Revocable sessions. No new dependency. Needs a new launcher file. | **Chosen** |
| B | `streamlit-authenticator` add-on | Users in a YAML file, disconnected from document ownership; new dependency; cookie set from an iframe (unreliable). | Rejected |
| C | Streamlit `st.login` for Google + a separate password system | Two session mechanisms; reload persistence issues reported. | Rejected |

## 6. Design

### 6.1 Launch

- A new launcher `protocol_extractor_v2/narrator_app.py` builds `app = st.App("protocol_extractor.py", routes=[...auth routes...], middleware=[AuthGate])`.
- The run scripts switch to it:
  - `run_v2*.cmd`, the `render.yaml` frontend command and the `Dockerfile.hf` frontend command change from `streamlit run protocol_extractor.py` to `streamlit run narrator_app.py`, with the same flags.
- `protocol_extractor.py` stays the page script. Its content is unchanged except that the earlier OIDC `app_security.require_login()` call is replaced (see 6.9).

### 6.2 New tables (created automatically by `create_all`)

- **`app_accounts`:** `user_id` (FK users, unique), `username` (unique, lowercase), `google_email` (nullable, unique, lowercase), `must_change_password` (bool), `created_by`, `created_at`, `disabled_reason` (nullable).
  - Login-capable accounts are rows here.
  - The bootstrap `admin@pip.local` user has **no row**, so it can never sign in.
- **`app_sessions`:** `id`, `token_hash` (SHA-256 of a 256-bit random token; the token itself is never stored), `user_id`, `created_at`, `last_seen_at`, `expires_at`, `ip`, `user_agent`, `revoked_at`.
- **`document_owners`:** `document_id`, `user_id`, `added_at`, `via` (`upload` | `reuse` | `admin`).
  - This is how one extraction belongs to several people (D5) without copying it.

Roles reuse `User.role`:

- **Administrator** = `admin` or `owner`.
- **User** = `operator` (can upload, build and review). This is the role the tool already gives uploaders.

### 6.3 HTTP routes (Starlette, served before Streamlit)

| Route | Purpose |
|---|---|
| `GET /login` | Renders the login page (mockup design) as plain HTML/CSS. No Streamlit widgets. |
| `POST /login` | Form post (CSRF token + username + password + "keep me signed in"). Runs the limiter, verifies, creates a session, sets the cookie, then 303 to `/` or `/change-password`. |
| `GET /auth/google` | Starts Google OIDC: Authlib, `state` + `nonce` + PKCE. |
| `GET /auth/google/callback` | Verifies the ID token (issuer, audience, nonce, `email_verified`). Maps the email to an account: invite-only, or the allowed domain if set. Creates a session and sets the cookie. |
| `GET/POST /change-password` | Forced at first sign-in when `must_change_password`. Also used by users to change their own password. |
| `GET/POST /setup` | First-run only: creates the first administrator. See 6.6. |
| `POST /logout` | Revokes the session, clears the cookie, redirects to `/login`. |

**Cookie:** `narrator_session`, set with `HttpOnly; SameSite=Lax; Path=/`. It also gets `Secure` when served over https.

**Lifetime:**

- Without "keep me signed in": a session cookie (ends when the browser closes), with a 12 h server expiry.
- With it: 30 days sliding.

### 6.4 The gate (AuthGate middleware + an in-script check)

- **Middleware** runs on every HTTP and websocket request. It skips `/login`, `/auth/*`, `/setup`, `/change-password`, static login assets and `/_stcore/health`.
  - It looks up the cookie's session (valid, not revoked, not expired, user active).
  - The page request with no valid session gets a 302 to `/login`.
  - The websocket `/_stcore/stream` with no valid session is refused, so no Streamlit content is ever served to a signed-out browser.
- **In-script:** a small `auth_context.current_user()` reads the cookie via `st.context.cookies` (sent with the websocket upgrade), resolves the session and returns `{user_id, username, display_name, is_admin}`.
  - The Study Library, Users screen and sidebar use it.
  - If it ever fails, the page shows "Signed out — sign in again" and stops (fail closed).

### 6.5 Password and Google rules

- **Passwords:** minimum 10 characters. Hashed with the existing `hash_password` and checked with `verify_password`.
- **Temporary passwords** are generated as three words plus 4 digits (as in the mockup). They are shown once, then only the hash is stored.
- **Limiter:** 5 failed attempts per username and per IP in 15 minutes, then 429 with "Sign-in paused, try again in N minutes". Same thresholds as the API.
- **Error messages** never reveal whether the username exists.
- **Google:**
  - Invite-only: the verified Google email must equal an account's `google_email`. By default that is the email field entered when the account is created.
  - When `Organization.settings["google_allowed_domain"]` is set, any verified email at that domain without an account is created as a **User** on first sign-in.
  - Unknown emails see: "This Google account hasn't been added to Narrator AI. Ask your administrator."
- **Google credentials:** `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` in `.env` or hosting secrets. When they are absent, the Google button is hidden and password login still works.
- **Redirect URIs** to register in Google Cloud: `http://localhost:8501/auth/google/callback` and each hosted https URL. Changing tunnel URLs cannot be used for Google.

### 6.6 First run and recovery (laptop must never be locked out)

**First run:**

- If no administrator account exists, `/login` redirects to `/setup`.
- `/setup` asks for a **setup code** that is printed in the server console at start-up (like Jupyter's token). This stops a visitor to a fresh hosted copy from claiming admin.
- It then creates the first administrator.

**Recovery:**

- `python protocol_extractor_v2/manage_users.py reset-admin <username>` prints a new temporary password.
- `manage_users.py create-admin` does the same for a new admin.
- Both run locally only and need no web access.

### 6.7 Study Library (D5)

**Visibility:**

- Administrators: all documents in the company space.
- Users: documents where they are in `document_owners`.

**Opening a document:** `load_document` and `review_region` apply the same check. A pasted `?open=<id>` for a document you don't own returns "not found".

**Upload/extract:**

- `extract_pdf` records an owner row for the signed-in user.
- On the existing cache-reuse path (same `file_hash`, already extracted) it **adds** an owner row (`via=reuse`) instead of re-extracting.
- The extraction pipeline itself is unchanged.

**Existing documents:**

- On first start, every existing document whose only owner is the bootstrap admin gets owner rows for **all administrators**.
- Admins get "Change owner…" in the row menu, to hand files to the right person.

**Screen** (mockup):

- tiles: Documents / Studies / Pages waiting for review;
- admins only: an "Everyone's files | My files" switch and an "Uploaded by" filter;
- a type filter and search (existing);
- a table: Document, Study, Type, Uploaded by, Uploaded, Review, Open.
- The existing "Open in this session" and "Extraction jobs" sections stay.

**Data source:** `list_library()` gains `uploaded_by` (username) and an `owners` list. The `Document` columns it reads today are unchanged.

### 6.8 Users screen (admins only; sidebar group "Admin")

- **Table:** Name, Username, Role, Status (Active / New password due / Switched off), Last sign-in, Files, and a Manage ▾ menu (Reset password, Switch off/on, Change role, Sign out everywhere).
- **Add a user:** Full name, Username, Google email (optional; defaults to blank), Temporary password (generated), Role, and "Ask for a new password at first sign-in".
- **After a reset or add:** a one-time panel shows the temporary password with a Copy button.
- **Google sign-in setting:** "Invite-only" (default) or "Anyone at domain: ____".
- **Rules:**
  - you cannot switch off or demote yourself or the last active administrator;
  - switching a user off or resetting their password revokes all their sessions;
  - every action is written to the audit log with the acting admin.

### 6.9 What changes in code written earlier today

- **Removed:** the per-user Organization tenancy in `pip_bridge` (`_tenant_org_user` per-user slugs).
  - Back to one shared org, plus `document_owners` filtering.
- **Removed:** the OIDC opt-in gate in `app_security.py` and `deploy/render_streamlit_secrets.py`.
  - Replaced by this login. `app_security.esc` and the deployment defaults stay.
- **Reverted:** the job-owner check added to `csr_ui_jobs.get_job` (CSR build plumbing, D6).
  - Jobs stay keyed by their random id in the user's own session.
- **Kept:** the per-user `_tenant_store` partition, keyed by the signed-in user.
- **Kept:** all API-side security fixes and the dependency upgrades.

### 6.10 Untouched (D6)

These files are not edited at all:

- `csr_composer_export.py`;
- `csr_export.py` (fill/export/checkpoint logic);
- `csr_assembly.py`, `csr_builder.py`, `csr_figures.py`, `csr_synopsis.py`, `csr_speed.py`;
- `csr_ui_jobs.py` (except the revert above);
- the composer/build sections of `pdf_extractor_ui.py`.

Allowed edits to `pdf_extractor_ui.py`:

- `_library_view` / `_lib_card_html` (library);
- a new Users view;
- the sidebar entry for Users;
- the signed-in user box with Sign out.

### 6.11 Builder notes (to confirm early)

- **Launcher:** confirm that `streamlit run narrator_app.py` (with `app = st.App(...)`) starts on this machine through the existing uv/venv launch path used by `run_v2.cmd`.
- **Websocket path:** confirm that the `st.App` middleware sees the `/_stcore/stream` websocket upgrade, so it can refuse it.
- **Hosted copies:** they only need the API keys, as before. A fresh hosted copy prints its setup code in the platform log.
- **Separate API service:** the FastAPI backend keeps its own API logins, unchanged.

## 7. Verification

- **Unit tests:**
  - password and limiter rules;
  - session create, expire and revoke;
  - cookie flags;
  - Google callback with mocked token checks (bad nonce, unverified email, unknown email, invited email, domain mode);
  - last-admin protection;
  - library visibility (admin, user, reuse adds owner, pasted id refused).
- **Browser test** (Playwright plugin):
  - sign in, reload, click every sidebar link, open a new tab: still signed in;
  - sign out: back to `/login`;
  - a switched-off user is signed out on the next request;
  - the websocket is refused without a cookie.
- **No-change check (D6):**
  - `git diff` shows no edits in the composer/build files listed in 6.10;
  - the regression suite stays green (147);
  - one CSR build after the change produces the same section structure as before.
- **Visual:** screenshots of `/login`, `/setup`, `/change-password`, the Users screen and the Study Library compared with the mockups.

## 8. Calls made by the designer (check these)

- Default role for new users is **User** (`operator`: upload, build, review).
- Session lifetimes: 12 h, or 30 days with "keep me signed in".
- Minimum password length is 10 characters.
- First-run setup code is printed in the console. Recovery is via `manage_users.py`.
- Existing documents are visible to all admins after the switch.
- The "CSRs built this month" tile is dropped (D6).
