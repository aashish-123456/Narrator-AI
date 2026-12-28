import textwrap

from narrator_auth.sessions import SessionUser

ADMIN = SessionUser(user_id="a", username="boss", display_name="Admin User", is_admin=True, must_change_password=False)
PRIYA = SessionUser(user_id="p", username="priya", display_name="Priya Sharma", is_admin=False,
                    must_change_password=False)

ROWS = [
    {"id": "1", "filename": "proto.pdf", "protocol_number": "PHA022121-C306", "document_type": "protocol",
     "owners": ["priya", "boss"], "uploaded_by": "priya", "review_count": 0, "page_count": 267,
     "created_at": "28 Dec 2026", "status": "complete", "sponsor": None, "coverage": 100.0},
    {"id": "2", "filename": "tlf.pdf", "protocol_number": "BL-M07D1-101", "document_type": "tlf",
     "owners": ["rahul"], "uploaded_by": "rahul", "review_count": 19, "page_count": 312,
     "created_at": "28 Dec 2026", "status": "needs_review", "sponsor": None, "coverage": 98.0},
    {"id": "3", "filename": "sap.pdf", "protocol_number": "PHA022121-C306", "document_type": "sap",
     "owners": ["boss"], "uploaded_by": "boss", "review_count": 6, "page_count": 84,
     "created_at": "27 Dec 2026", "status": "needs_review", "sponsor": None, "coverage": 99.0},
]


def test_admin_sees_all_with_uploaded_by_column():
    from narrator_auth import library_view as lv
    assert [r["id"] for r in lv.filter_rows(ROWS, user=ADMIN, scope="everyone")] == ["1", "2", "3"]
    assert [r["id"] for r in lv.filter_rows(ROWS, user=ADMIN, scope="mine")] == ["1", "3"]
    assert [r["id"] for r in lv.filter_rows(ROWS, user=ADMIN, scope="everyone", uploaded_by="rahul")] == ["2"]
    html = lv.table_html(ROWS, user=ADMIN)
    assert "Uploaded by" in html and "rahul" in html


def test_non_admin_sees_only_own_rows_no_switch():
    from narrator_auth import library_view as lv
    rows = lv.filter_rows(ROWS, user=PRIYA, scope="everyone")      # scope ignored for users
    assert [r["id"] for r in rows] == ["1"]
    assert "Uploaded by" not in lv.table_html(rows, user=PRIYA)


def test_library_stats_and_search():
    from narrator_auth import library_view as lv
    s = lv.stats(ROWS)
    assert s == {"documents": 3, "studies": 2, "pages_to_review": 25}
    assert [r["id"] for r in lv.filter_rows(ROWS, user=ADMIN, scope="everyone", query="bl-m07")] == ["2"]
    assert [r["id"] for r in lv.filter_rows(ROWS, user=ADMIN, scope="everyone", doc_type="sap")] == ["3"]


def test_table_escapes_document_text():
    from narrator_auth import library_view as lv
    bad = [dict(ROWS[0], filename="<img src=x onerror=alert(1)>.pdf")]
    assert "<img src=x" not in lv.table_html(bad, user=ADMIN)


def _app(script):
    from streamlit.testing.v1 import AppTest
    return AppTest.from_string(textwrap.dedent(script), default_timeout=60)


def test_users_nav_only_for_admin():
    from narrator_auth import users_view
    assert users_view.visible_to(ADMIN) is True and users_view.visible_to(PRIYA) is False
    at = _app("""
        from narrator_auth import users_view
        from narrator_auth.sessions import SessionUser
        users_view.render(SessionUser(user_id='p', username='priya', display_name='P', is_admin=False,
                                      must_change_password=False))
    """).run()
    assert any("Only administrators can manage users." in e.value for e in at.info)


def test_add_user_shows_temp_password_once():
    at = _app("""
        import streamlit as st
        from narrator_auth import users_view
        users_view._show_temp_password_once()
    """)
    at.session_state["_auth_temp_pw"] = {"username": "anjali.rao", "password": "river-cobalt-5307"}
    at.run()
    assert any("river-cobalt-5307" in c.value for c in at.code)
    at.run()
    assert not any("river-cobalt-5307" in c.value for c in at.code)


def test_signed_out_stops_page():
    at = _app("""
        import streamlit as st
        from narrator_auth import context
        context.current_user = lambda: None
        context.require_user()
        st.write("SECRET PAGE")
    """).run()
    assert not any("SECRET PAGE" in m.value for m in at.markdown)
    assert any("signed out" in m.value.lower() for m in list(at.markdown) + list(at.warning))


def test_admin_cannot_reset_own_password_from_users_screen():
    """Review #4: resetting your own password would sign you out before the temp password shows."""
    from narrator_auth import users_view
    assert users_view.can_reset(ADMIN, {"user_id": "a"}) is False
    assert users_view.can_reset(ADMIN, {"user_id": "p"}) is True


def test_delete_needs_confirmation_and_not_self():
    from narrator_auth import users_view
    assert users_view.can_delete(ADMIN, {"user_id": "a"}) is False
    assert users_view.can_delete(ADMIN, {"user_id": "p"}) is True
    text = users_view.delete_confirmation_text({"full_name": "Priya Sharma", "username": "priya", "files": 3})
    assert "Delete Priya Sharma (priya)?" in text and "3 files" in text and "stay in the library" in text
