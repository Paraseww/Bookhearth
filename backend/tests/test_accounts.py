import sqlite3

from app.accounts import SESSION_DAYS, AccountStore

DAY = 86400.0


def make(tmp_path):
    return AccountStore(str(tmp_path / "accounts.db"))


def sign_in(store, sub="sub-a", email="a@example.com", name="A"):
    return store.upsert_google_user(sub, email, name, "http://pic", True)


def test_same_sub_is_same_user_and_details_refresh(tmp_path):
    store = make(tmp_path)
    first = sign_in(store)
    again = store.upsert_google_user("sub-a", "new@example.com", "New Name", "http://new", False)
    assert again.id == first.id
    assert again.email == "new@example.com"
    assert again.name == "New Name"
    assert again.picture == "http://new"
    assert again.email_verified is False
    assert store.get_user(first.id) == again


def test_different_sub_same_email_is_new_user(tmp_path):
    store = make(tmp_path)
    a = sign_in(store, sub="s1", email="same@example.com")
    b = sign_in(store, sub="s2", email="same@example.com")
    assert a.id != b.id


def test_first_user_id(tmp_path):
    store = make(tmp_path)
    assert store.first_user_id() is None
    a = sign_in(store, sub="s1")
    sign_in(store, sub="s2")
    assert store.first_user_id() == a.id
    assert store.get_user("nope") is None


def test_session_round_trip(tmp_path):
    store = make(tmp_path)
    user = sign_in(store)
    token = store.create_session(user.id)
    assert store.user_for_token(token) == user


def test_db_stores_only_hash(tmp_path):
    store = make(tmp_path)
    user = sign_in(store)
    token = store.create_session(user.id)
    con = sqlite3.connect(str(tmp_path / "accounts.db"))
    rows = con.execute("SELECT * FROM sessions").fetchall()
    con.close()
    assert rows
    assert token not in repr(rows)


def test_expired_session_is_none_and_deleted(tmp_path):
    store = make(tmp_path)
    user = sign_in(store)
    token = store.create_session(user.id, now=1000.0)
    assert store.user_for_token(token, now=1000.0 + 31 * DAY) is None
    con = sqlite3.connect(str(tmp_path / "accounts.db"))
    assert con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
    con.close()


def expires(tmp_path):
    con = sqlite3.connect(str(tmp_path / "accounts.db"))
    value = con.execute("SELECT expires_at FROM sessions").fetchone()[0]
    con.close()
    return value


def test_session_slides_once_a_day(tmp_path):
    store = make(tmp_path)
    user = sign_in(store)
    t0 = 1000.0
    token = store.create_session(user.id, now=t0)
    assert expires(tmp_path) == t0 + SESSION_DAYS * DAY
    assert store.user_for_token(token, now=t0 + 2 * DAY) == user
    slid = expires(tmp_path)
    assert abs(slid - (t0 + 32 * DAY)) < 1
    assert store.user_for_token(token, now=t0 + 2 * DAY + 3600) == user
    assert expires(tmp_path) == slid


def test_garbage_and_empty_token_none(tmp_path):
    store = make(tmp_path)
    assert store.user_for_token("") is None
    assert store.user_for_token("x" * 500) is None


def test_deleted_session_none(tmp_path):
    store = make(tmp_path)
    user = sign_in(store)
    token = store.create_session(user.id)
    store.delete_session(token)
    assert store.user_for_token(token) is None
    store.delete_session("never-existed")


def test_expired_sessions_deleted_on_start(tmp_path):
    store = make(tmp_path)
    user = sign_in(store)
    store.create_session(user.id, now=1.0)
    make(tmp_path)
    con = sqlite3.connect(str(tmp_path / "accounts.db"))
    assert con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
    con.close()


def test_ai_settings_round_trip_per_user(tmp_path):
    store = make(tmp_path)
    a = sign_in(store, sub="s1")
    b = sign_in(store, sub="s2")
    assert store.get_ai_settings(a.id) == {}
    assert store.get_ai_settings("unknown") == {}
    store.set_ai_settings(a.id, {"claude_account": "app", "model": "x"})
    store.set_ai_settings("unknown", {"a": 1})
    assert store.get_ai_settings(a.id) == {"claude_account": "app", "model": "x"}
    assert store.get_ai_settings(b.id) == {}


def test_accounts_db_is_private(tmp_path):
    import os
    import stat

    from app.accounts import AccountStore

    path = tmp_path / "accounts.db"
    AccountStore(str(path))
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
