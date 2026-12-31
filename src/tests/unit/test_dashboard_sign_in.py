"""The dashboard's sign-in, against the real app with API-key auth on."""

import re
from base64 import b64decode

import pytest
from fastapi.testclient import TestClient
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.websockets import WebSocketDisconnect

pytestmark = pytest.mark.unit

_KEY = "sign-in-test-key"
_CALLBACK = "/dashboard/_dash-update-component"
# Every route that answers a caller holding neither the key nor a session. Adding one is a decision.
_OPEN_ROUTES = {"/", "/login", "/health", "/api/health", "/v1/health", "/v1/health/live", "/v1/health/ready"}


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


def test_a_restart_ends_every_session(browser, monkeypatch):
    import security

    _sign_in(browser)
    monkeypatch.setattr(security, "_SESSION_TOKEN", "the-next-process")
    assert browser.get("/dashboard/").status_code == 401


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
