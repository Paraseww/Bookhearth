"""Echo needs a connected Claude account: every book route answers 409 until then."""
import pytest
from fastapi.routing import APIRoute

from app.deps import require_ai

DETAIL = "Connect Claude to use Echo."

# (method, path) routes that work without AI.
EXEMPT = {
    ("GET", "/api/llm/status"),
    ("GET", "/api/voices"),
    ("GET", "/api/audio/{filename}"),
    ("GET", "/api/books"),
    ("DELETE", "/api/books/{book_id}"),
}
EXEMPT_PREFIXES = ("/api/settings/",)


@pytest.fixture
def signed_in():
    """Override of the conftest fixture: these tests run signed out."""
    yield


GATED = [
    ("post", "/api/upload"),
    ("post", "/api/books/b/chapters/c/enhance-layout"),
    ("get", "/api/books/b"),
    ("get", "/api/books/b/chapters/c"),
    ("post", "/api/books/b/chapters/c/fixes"),
    ("post", "/api/books/b/chapters/c/clean-script"),
    ("post", "/api/books/b/chapters/c/cast-dialogue"),
    ("post", "/api/books/b/chapters/c/synthesize"),
    ("get", "/api/books/b/chapters/c/agent"),
    ("post", "/api/books/b/chapters/c/agent/focus"),
    ("post", "/api/books/b/chapters/c/agent/retry"),
    ("get", "/api/books/b/chapters/c/spots"),
]


@pytest.mark.parametrize("method,path", GATED)
def test_gated_route_returns_409_when_signed_out(client, method, path):
    res = getattr(client, method)(path)
    assert res.status_code == 409
    assert res.json()["detail"] == DETAIL


def test_exempt_routes_work_signed_out(client, books_db):
    assert client.get("/api/llm/status").status_code == 200
    assert client.get("/api/settings/claude").status_code == 200
    assert client.get("/api/voices").status_code == 200
    assert client.get("/api/books").status_code == 200
    assert client.delete("/api/books/nope").status_code != 409


def test_every_route_is_gated_or_exempt():
    from app.main import app

    ungated = []
    for route in app.routes:
        if not isinstance(route, APIRoute) or not route.path.startswith("/api/"):
            continue
        gated = any(d.call is require_ai for d in route.dependant.dependencies)
        for method in route.methods - {"HEAD", "OPTIONS"}:
            exempt = (method, route.path) in EXEMPT or route.path.startswith(EXEMPT_PREFIXES)
            if not gated and not exempt:
                ungated.append(f"{method} {route.path}")
    assert not ungated, f"routes neither gated by require_ai nor exempt: {ungated}"
