"""The Host check: which names canopy answers to, over HTTP and WebSocket."""

import ast
from pathlib import Path

import pytest
from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient

from middleware import HostCheckMiddleware

pytestmark = pytest.mark.unit

_FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


@pytest.fixture
def client():
    app = FastAPI()

    @app.get("/")
    def root():
        return {"ok": True}

    @app.websocket("/ws")
    async def ws(websocket: WebSocket):
        await websocket.accept()
        await websocket.send_text("ok")
        await websocket.close()

    app.add_middleware(HostCheckMiddleware, allowed_hosts=["Canopy.Example.com"], allowed_origins=["https://ingress.example.org:8443"])
    return TestClient(app)


@pytest.mark.parametrize("host", ["localhost:8050", "127.0.0.1:8050", "[::1]:8050", "10.1.2.3", "juniper-canopy:8050", "canopy.example.com", "CANOPY.example.com:443", "ingress.example.org"])
def test_own_names_are_served(client, host):
    assert client.get("/", headers={"Host": host}).status_code == 200


@pytest.mark.parametrize("host", ["other.example", "127.0.0.1.other.example:8050", "localhost.other.example", "sub.canopy.example.com", "localhost.", "user@localhost", "localhost/x", "[other.example]", ""])
def test_other_names_are_refused(client, host):
    assert client.get("/", headers={"Host": host}).status_code == 400


def test_websocket_upgrade_is_checked_too(client):
    with client.websocket_connect("/ws", headers={"Host": "localhost:8050"}) as ws:
        assert ws.receive_text() == "ok"
    with pytest.raises(Exception) as refused, client.websocket_connect("/ws", headers={"Host": "other.example"}):
        pass
    assert refused.value.status_code == 400


def test_canopy_applies_the_check():
    from main import app

    client = TestClient(app)
    assert client.get("/v1/health/live").status_code == 200
    for path in ("/v1/health/live", "/dashboard/", "/api/status"):
        assert client.get(path, headers={"Host": "other.example"}).status_code == 400


def test_no_frontend_module_reads_the_flask_request():
    """A callback's self-calls carry the server's key, so no address may come from the request."""
    readers = [path.name for path in _FRONTEND.rglob("*.py") for node in ast.walk(ast.parse(path.read_text())) if isinstance(node, ast.ImportFrom) and node.module == "flask" and any(alias.name == "request" for alias in node.names)]
    assert readers == []
