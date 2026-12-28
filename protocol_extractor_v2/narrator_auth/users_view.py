"""Users screen for administrators (design: Narrator_AI_users_mockup.png)."""
from __future__ import annotations

import html

from pip_api.db.models import Role

_STATUS = {"active": ("Active", "nl-ok"), "password_due": ("New password due", "nl-warn"),
           "off": ("Switched off", "nl-offp")}
CSS = """<style>
.nu-tbl{width:100%;border-collapse:collapse;background:#fff;border:1px solid #e3e6ef;border-radius:12px;overflow:hidden}
.nu-tbl th{text-align:left;font-size:12.5px;color:#5b6478;font-weight:600;padding:11px 12px;border-bottom:1px solid #e3e6ef;background:#fafbfd;white-space:nowrap}
.nu-tbl td{padding:11px 12px;border-bottom:1px solid #eef0f5;font-size:14px;white-space:nowrap}
.nu-tbl tr:last-child td{border-bottom:0}
.nl-pill{display:inline-block;padding:3px 9px;border-radius:999px;font-size:12.5px;font-weight:600}
.nl-ok{background:#e7f7ec;color:#16a34a}.nl-warn{background:#fdf1dd;color:#b45309}.nl-offp{background:#eef0f3;color:#6b7280}
.nu-ad{background:#eef0ff;color:#4f46e5}.nu-us{background:#f1f3f9;color:#3a4160}
[data-testid='stFormSubmitButton'] button{background:linear-gradient(90deg,#4f46e5,#7c5cf0)!important;border:0!important;color:#fff!important}
[data-testid='stRadio'] input{accent-color:#4f46e5}
[data-testid='stRadio'] [role='radio'][aria-checked='true'] div:first-child{background:#4f46e5!important;border-color:#4f46e5!important}
</style>"""


def can_reset(user, person: dict) -> bool:
    """Resetting your OWN password here would sign you out before the temporary password is
    shown; use Change password on the sign-in pages instead."""
    return str(person.get("user_id")) != str(getattr(user, "user_id", None))


def can_delete(user, person: dict) -> bool:
    """You can't delete your own account (another administrator has to)."""
    return str(person.get("user_id")) != str(getattr(user, "user_id", None))


def delete_confirmation_text(person: dict) -> str:
    n = int(person.get("files") or 0)
    files = f"Their {n} file{'s' if n != 1 else ''} stay in the library" if n else "Any files they uploaded stay in the library"
    return (f"Delete {person['full_name']} ({person['username']})? They lose access immediately and can't "
            f"sign in again. {files} for administrators, who can hand them to someone else with Change owner.")


def visible_to(user) -> bool:
    return bool(user is not None and user.is_admin)


def _e(s) -> str:
    return html.escape("" if s is None else str(s), quote=True)


def _when(dt) -> str:
    return dt.strftime("%d %b %Y, %H:%M") if dt else "Never"


def _show_temp_password_once() -> None:
    """The temporary password is shown exactly once, then forgotten."""
    import streamlit as st
    info = st.session_state.pop("_auth_temp_pw", None)
    if not info:
        return
    st.success(f"Give {info['username']} this temporary password. They'll choose their own when they "
               "sign in. It won't be shown again.")
    st.code(info["password"], language=None)


def _table_html(people) -> str:
    rows = []
    for p in people:
        lab, cls = _STATUS[p["status"]]
        role = ("<span class='nl-pill nu-ad'>Administrator</span>" if p["is_admin"]
                else "<span class='nl-pill nu-us'>User</span>")
        rows.append(f"<tr><td>{_e(p['full_name'])}</td><td>{_e(p['username'])}</td><td>{role}</td>"
                    f"<td><span class='nl-pill {cls}'>{lab}</span></td><td>{_e(_when(p['last_sign_in']))}</td>"
                    f"<td>{p['files']}</td><td>{_e(p['google_email'] or '—')}</td></tr>")
    return ("<div style='overflow-x:auto;max-width:100%'><table class='nu-tbl'><tr><th>Name</th><th>Username</th><th>Role</th><th>Status</th>"
            "<th>Last sign-in</th><th>Files</th><th>Google email</th></tr>" + "".join(rows) + "</table></div>")


def render(user) -> None:
    import streamlit as st
    if not visible_to(user):
        st.info("Only administrators can manage users.")
        return
    from pip_api.db.base import session_scope
    from . import accounts, sessions
    st.markdown(CSS, unsafe_allow_html=True)
    _gone = st.session_state.pop("_nu_deleted", None)
    if _gone:
        st.success(f"Deleted {_gone}. They can no longer sign in.")
    _show_temp_password_once()
    with session_scope() as db:
        people = accounts.list_accounts(db)
        domain = accounts.get_google_domain(db)
    left, right = st.columns([2.2, 1])
    with left:
        st.markdown(_table_html(people), unsafe_allow_html=True)
        st.write("")
        labels = {f"{p['full_name']} ({p['username']})": p for p in people}
        pick = st.selectbox("Manage a user", list(labels), key="nu_pick")
        p = labels[pick]
        c1, c2, c3, c4, c5 = st.columns(5)
        try:
            with session_scope() as db:
                if c1.button("Reset password", key="nu_reset", use_container_width=True,
                             disabled=not can_reset(user, p),
                             help=None if can_reset(user, p) else "To change your own password, use /change-password"):
                    temp = accounts.reset_password(db, p["user_id"], actor_id=user.user_id)
                    st.session_state["_auth_temp_pw"] = {"username": p["username"], "password": temp}
                    st.rerun()
                on = p["status"] != "off"
                if c2.button("Switch off" if on else "Switch on", key="nu_active", use_container_width=True,
                             disabled=(p["user_id"] == user.user_id and on)):
                    accounts.set_active(db, p["user_id"], not on, actor_id=user.user_id)
                    st.rerun()
                to_admin = not p["is_admin"]
                if c3.button("Make administrator" if to_admin else "Make user", key="nu_role",
                             use_container_width=True):
                    accounts.set_role(db, p["user_id"], Role.ADMIN if to_admin else Role.OPERATOR,
                                      actor_id=user.user_id)
                    st.rerun()
                if c4.button("Sign out everywhere", key="nu_signout", use_container_width=True):
                    n = sessions.revoke_all(db, p["user_id"])
                    st.success(f"Signed {p['username']} out of {n} session{'s' if n != 1 else ''}.")
                if c5.button("Delete user", key="nu_delete", use_container_width=True,
                             disabled=not can_delete(user, p),
                             help=None if can_delete(user, p) else "Another administrator has to delete your account"):
                    st.session_state["_nu_confirm_delete"] = str(p["user_id"])
            if st.session_state.get("_nu_confirm_delete") == str(p["user_id"]):
                st.warning(delete_confirmation_text(p))
                y, n_ = st.columns([1, 1])
                if y.button("Yes, delete this user", key="nu_delete_yes", type="primary", use_container_width=True):
                    with session_scope() as db:
                        accounts.delete_account(db, p["user_id"], actor_id=user.user_id)
                    st.session_state.pop("_nu_confirm_delete", None)
                    st.session_state["_nu_deleted"] = p["username"]
                    st.rerun()
                if n_.button("Cancel", key="nu_delete_no", use_container_width=True):
                    st.session_state.pop("_nu_confirm_delete", None)
                    st.rerun()
        except (accounts.LastAdminError, PermissionError, ValueError) as e:
            st.error(str(e))
        with st.expander("Link a Google account"):
            g = st.text_input("Google email", value=p["google_email"] or "", key=f"nu_g_{p['username']}")
            if st.button("Save Google email", key="nu_g_save"):
                try:
                    with session_scope() as db:
                        accounts.set_google_email(db, p["user_id"], g, actor_id=user.user_id)
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))
    with right:
        st.markdown("#### Add a user")
        st.caption("Only administrators can add users. They sign in with this username and the "
                   "temporary password, then choose their own.")
        with st.form("nu_add", clear_on_submit=True):
            name = st.text_input("Full name")
            uname = st.text_input("Username", placeholder="e.g. anjali.rao")
            gmail = st.text_input("Google email (optional)", placeholder="anjali@company.com")
            role = st.radio("Role", ["User — sees own files", "Administrator — sees all files, manages users"])
            must = st.checkbox("Ask for a new password at first sign-in", value=True)
            if st.form_submit_button("Add user", type="primary", use_container_width=True):
                temp = accounts.generate_temp_password()
                try:
                    with session_scope() as db:
                        acc = accounts.create_account(
                            db, full_name=name, username=uname, password=temp,
                            role=Role.ADMIN if role.startswith("Administrator") else Role.OPERATOR,
                            google_email=gmail or None, must_change=must, created_by=user.user_id)
                    st.session_state["_auth_temp_pw"] = {"username": acc.username, "password": temp}
                    st.rerun()
                except ValueError as e:
                    st.error(str(e))
        st.markdown("#### Google sign-in")
        mode = st.radio("Who can use Continue with Google", ["Invite-only (people added here)",
                                                             "Anyone at a company domain"],
                        index=1 if domain else 0, key="nu_gmode")
        d = st.text_input("Company domain", value=domain, placeholder="company.com", key="nu_gdom",
                          disabled=mode.startswith("Invite"))
        if st.button("Save Google setting", key="nu_gsave"):
            try:
                with session_scope() as db:
                    accounts.set_google_domain(db, "" if mode.startswith("Invite") else d, actor_id=user.user_id)
                st.success("Saved.")
            except ValueError as e:
                st.error(str(e))
