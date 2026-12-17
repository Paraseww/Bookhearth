"""Claude use shown to the reader, and their Echo choices (automatic preparing, character voices)."""
from app import deps


def test_usage_route_gives_today_week_and_book(user_client):
    c = user_client("usage@example.com")
    user = deps.accounts.upsert_google_user("sub-usage@example.com", "usage@example.com", "usage", "", True)
    deps.user_ai.ledger.record(user.id, {"input_tokens": 900, "output_tokens": 100}, book_id="b1", task="guide")
    r = c.get("/api/settings/claude/usage", params={"book_id": "b1"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["today"] == {"calls": 1, "tokens": 1000, "cache_read": 0}
    assert body["book"]["calls"] == 1


def test_usage_is_per_user(user_client):
    a = user_client("ua@example.com")
    user_client("ub@example.com")
    ub = deps.accounts.upsert_google_user("sub-ub@example.com", "ub@example.com", "ub", "", True)
    deps.user_ai.ledger.record(ub.id, {"input_tokens": 5}, task="guide")
    assert a.get("/api/settings/claude/usage").json()["today"]["calls"] == 0


def test_echo_choices_default_and_saved(user_client):
    c = user_client("prefs@example.com")
    assert c.get("/api/settings/echo").json() == {"ai_auto": True, "character_voices": True}
    r = c.put("/api/settings/echo", json={"ai_auto": False})
    assert r.json() == {"ai_auto": False, "character_voices": True}
    c.put("/api/settings/echo", json={"character_voices": False})
    assert c.get("/api/settings/echo").json() == {"ai_auto": False, "character_voices": False}
