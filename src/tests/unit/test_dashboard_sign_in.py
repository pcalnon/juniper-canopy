"""The dashboard's sign-in, against the real app with API-key auth on."""

import json
import re
from base64 import b64decode

import pytest
from fastapi.testclient import TestClient
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.websockets import WebSocketDisconnect

from tests.unit.test_shared_tokens import FakeRedis

pytestmark = pytest.mark.unit

_KEY = "sign-in-test-key"
_CONTROL = "ws://localhost:8050/ws/control"  # a relative path would go to another host, without the cookie
_CALLBACK = "/dashboard/_dash-update-component"
# Every route that answers a caller holding neither the key nor a session. Adding one is a decision.
# /logout is one: without a session it only redirects to /login.
_OPEN_ROUTES = {"/", "/login", "/logout", "/health", "/api/health", "/v1/health", "/v1/health/live", "/v1/health/ready"}


@pytest.fixture
def browser(monkeypatch):
    """A browser with no session, against an app whose one auth handler has a key."""
    import main
    import security

    monkeypatch.setattr(main.api_key_auth, "_api_keys", {_KEY})
    monkeypatch.setattr(main.api_key_auth, "_enabled", True)
    monkeypatch.setattr(security, "_api_key_auth", main.api_key_auth)
    return TestClient(main.app, base_url="http://localhost:8050", follow_redirects=False, raise_server_exceptions=False)


def _sign_in(browser):
    return browser.post("/login", data={"api_key": _KEY})


def test_a_page_visit_is_sent_to_sign_in(browser):
    resp = browser.get("/dashboard/", headers={"Accept": "text/html"})
    assert (resp.status_code, resp.headers["location"]) == (303, "/login")
    page = browser.get("/login")
    assert page.status_code == 200
    assert 'name="api_key"' in page.text


@pytest.mark.parametrize("path", ["/dashboard/", "/dashboard/_dash-layout", "/dashboard/_dash-dependencies"])
def test_dashboard_data_needs_a_sign_in(browser, path):
    assert browser.get(path).status_code == 401
    assert _sign_in(browser).status_code == 303
    assert browser.get(path).status_code == 200


def test_the_callback_route_needs_a_sign_in(browser):
    assert browser.post(_CALLBACK, json={}).status_code == 401
    assert browser.post(_CALLBACK, json={}, headers={"X-API-Key": "wrong"}).status_code == 401


def test_a_wrong_key_does_not_sign_in(browser):
    for form in ({"api_key": "wrong"}, {"api_key": ""}, {}):
        assert browser.post("/login", data=form).status_code == 401
    assert browser.get("/dashboard/").status_code == 401


def test_the_key_header_works_without_a_session(browser):
    assert browser.get("/dashboard/_dash-layout", headers={"X-API-Key": _KEY}).status_code == 200


def test_the_cookie_does_not_hold_the_key_and_scripts_cannot_read_it(browser):
    cookie = _sign_in(browser).headers["set-cookie"]
    assert "httponly" in cookie.lower() and "samesite=strict" in cookie.lower()
    assert _KEY not in b64decode(browser.cookies["canopy_session"].split(".")[0]).decode()


def _restart(monkeypatch):
    """What a restart does to the tokens canopy keeps in memory."""
    import csrf
    import security

    monkeypatch.setattr(security, "_session_store", None)
    monkeypatch.setattr(csrf, "_csrf_store", None)


def test_a_restart_ends_every_session(browser, monkeypatch):
    """Without Redis; ``test_with_redis_a_session_and_a_csrf_token_outlive_a_restart`` is the other half."""
    _sign_in(browser)
    _restart(monkeypatch)
    assert browser.get("/dashboard/").status_code == 401


@pytest.fixture
def redis(monkeypatch):
    import shared_tokens

    server = FakeRedis()
    monkeypatch.setattr(shared_tokens, "_redis", shared_tokens.RedisTokens(server, ttl_seconds=3600))
    return server


def test_with_redis_a_session_and_a_csrf_token_outlive_a_restart(browser, monkeypatch, redis):
    _sign_in(browser)
    token = browser.get("/api/csrf").json()["csrf_token"]
    session_id = json.loads(b64decode(browser.cookies["canopy_session"].split(".")[0]))["signed_in"]
    assert not [text for text in (*redis.data, *redis.data.values()) if token in text or session_id in text or _KEY in text]
    _restart(monkeypatch)
    assert browser.get("/dashboard/").status_code == 200
    with browser.websocket_connect(_CONTROL, _skip_csrf=True) as ws:
        ws.send_json({"type": "auth", "csrf_token": token})
        ws.send_json({"command": "no-such-command"})
        assert "no-such-command" in ws.receive_text() + ws.receive_text()
    redis.down = True
    assert browser.get("/dashboard/").status_code == 200  # memory knows it again


def test_with_redis_a_rotated_key_still_ends_every_session(browser, monkeypatch, redis):
    import main

    _sign_in(browser)
    _restart(monkeypatch)
    monkeypatch.setattr(main.api_key_auth, "_api_keys", {"the-next-key"})
    assert browser.get("/dashboard/").status_code == 401


@pytest.mark.parametrize("restart", [False, True])
def test_sign_out_ends_the_session_for_a_copied_cookie_too(browser, monkeypatch, redis, restart):
    _sign_in(browser)
    copied = browser.cookies["canopy_session"]
    resp = browser.post("/logout", headers={"Origin": "http://localhost:8050"})
    assert (resp.status_code, resp.headers["location"]) == (303, "/login")
    assert "canopy_session" not in browser.cookies
    if restart:
        _restart(monkeypatch)
    browser.cookies.set("canopy_session", copied)
    assert browser.get("/dashboard/").status_code == 401


def test_sign_out_closes_the_sessions_own_sockets(browser):
    other = TestClient(browser.app, base_url="http://localhost:8050", follow_redirects=False)
    _sign_in(browser)
    _sign_in(other)
    from communication.websocket_manager import websocket_manager

    with browser, browser.websocket_connect(_CONTROL) as ws, other.websocket_connect(_CONTROL) as kept:
        for socket in (ws, kept):
            socket.send_json({"command": "no-such-command"})
            while "no-such-command" not in socket.receive_text():
                pass
        browser.post("/logout")
        with pytest.raises(WebSocketDisconnect) as closed:
            for _ in range(1000):  # what was already on its way comes first
                ws.receive_text()
        assert closed.value.code == 4001
        assert len(websocket_manager.active_connections) == 1


def test_another_origin_cannot_sign_the_user_out(browser):
    _sign_in(browser)
    assert browser.post("/logout", headers={"Origin": "http://localhost:9999"}).status_code == 403
    assert browser.get("/dashboard/").status_code == 200


def test_the_cookies_signing_key_can_come_from_a_file(monkeypatch, tmp_path):
    from security import configured_session_key

    monkeypatch.setenv("JUNIPER_CANOPY_SESSION_SECRET_KEY", "from-the-environment")
    assert configured_session_key() == "from-the-environment"
    (tmp_path / "key").write_text("from-the-file\n")
    monkeypatch.setenv("JUNIPER_CANOPY_SESSION_SECRET_KEY_FILE", str(tmp_path / "key"))
    assert configured_session_key() == "from-the-file"


def test_another_origin_cannot_use_the_session(browser):
    """The cookie is SameSite=Strict, but another port of the same host is the same site."""
    _sign_in(browser)
    for origin in ("http://localhost:9999", "http://other.example", "null"):
        assert browser.post(_CALLBACK, json={}, headers={"Origin": origin}).status_code == 403
    assert browser.post(_CALLBACK, json={}, headers={"Origin": "http://localhost:8050"}).status_code != 403


def test_an_active_session_is_renewed(browser, monkeypatch):
    import security

    _sign_in(browser)
    assert "set-cookie" not in browser.get("/dashboard/_dash-layout").headers
    monkeypatch.setattr(security, "_SESSION_REFRESH_SECONDS", 0)
    assert "canopy_session=" in browser.get("/dashboard/_dash-layout").headers["set-cookie"]


def test_without_a_key_the_dashboard_stays_open():
    from main import app

    client = TestClient(app, follow_redirects=False)
    assert client.get("/dashboard/").status_code == 200
    assert client.get("/login").headers["location"] == "/dashboard/"


def _all_routes(router):
    """Every route, those of an included router too (FastAPI keeps it as one wrapper entry)."""
    for route in router.routes:
        included = getattr(route, "original_router", None)
        yield from _all_routes(included) if included is not None else [route]


def test_no_other_route_answers_without_the_key_or_a_session(browser):
    from main import app

    answered = set()
    for route in _all_routes(app):
        path = re.sub(r"\{[^}]*\}", "x", route.path)
        if isinstance(route, WebSocketRoute):
            try:
                with browser.websocket_connect(path, _skip_csrf=True):
                    answered.add(route.path)
            except WebSocketDisconnect as closed:
                assert closed.code == 4001
        elif isinstance(route, Route):
            answered |= {route.path for method in route.methods if browser.request(method, path).status_code not in (401, 403)}
        elif isinstance(route, Mount) and browser.get(f"{path}/").status_code not in (401, 403):
            answered.add(route.path)
    assert answered - {"/metrics"} == _OPEN_ROUTES
