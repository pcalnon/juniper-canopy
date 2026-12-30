"""Tests for Phase B-pre-a WebSocket security: origin validation, per-IP caps, audit logger."""

import json
from unittest.mock import AsyncMock

import pytest

from ws_security import validate_origin


@pytest.mark.unit
class TestOriginValidation:
    """Test origin allowlist validation (M-SEC-01b)."""

    def _make_ws(self, origin=None):
        ws = AsyncMock()
        headers = {}
        if origin is not None:
            headers["origin"] = origin
        ws.headers = headers
        return ws

    def test_origin_allowlist_accepts_configured_origin(self):
        ws = self._make_ws("http://localhost:8050")
        assert validate_origin(ws, ["http://localhost:8050"]) is True

    def test_origin_allowlist_rejects_third_party(self):
        ws = self._make_ws("http://evil.example.com")
        assert validate_origin(ws, ["http://localhost:8050"]) is False

    def test_origin_allowlist_rejects_missing_origin(self):
        ws = self._make_ws(origin=None)
        assert validate_origin(ws, ["http://localhost:8050"]) is False

    def test_empty_allowlist_rejects_all_fail_closed(self):
        ws = self._make_ws("http://localhost:8050")
        assert validate_origin(ws, []) is False

    def test_origin_case_insensitive(self):
        ws = self._make_ws("HTTP://LOCALHOST:8050")
        assert validate_origin(ws, ["http://localhost:8050"]) is True

    def test_origin_port_significant(self):
        ws = self._make_ws("http://localhost:9999")
        assert validate_origin(ws, ["http://localhost:8050"]) is False

    def test_origin_trailing_slash_ignored(self):
        ws = self._make_ws("http://localhost:8050/")
        assert validate_origin(ws, ["http://localhost:8050"]) is True

    def test_multiple_allowed_origins(self):
        ws = self._make_ws("http://127.0.0.1:8050")
        assert validate_origin(ws, ["http://localhost:8050", "http://127.0.0.1:8050"]) is True


@pytest.mark.unit
class TestPerIpLimit:
    """Test per-IP connection caps on canopy websocket_manager (M-SEC-04)."""

    def _make_ws_with_ip(self, ip="127.0.0.1"):
        ws = AsyncMock()
        ws.client = (ip, 12345)
        return ws

    def test_per_ip_allows_under_limit(self):
        from communication.websocket_manager import WebSocketManager

        mgr = WebSocketManager()
        ws = self._make_ws_with_ip("10.0.0.1")
        assert mgr.check_per_ip_limit(ws, max_per_ip=5) is True
        assert mgr._per_ip_counts["10.0.0.1"] == 1

    def test_per_ip_cap_enforced(self):
        from communication.websocket_manager import WebSocketManager

        mgr = WebSocketManager()
        for _ in range(5):
            ws = self._make_ws_with_ip("10.0.0.1")
            mgr.check_per_ip_limit(ws, max_per_ip=5)
        ws6 = self._make_ws_with_ip("10.0.0.1")
        assert mgr.check_per_ip_limit(ws6, max_per_ip=5) is False

    def test_per_ip_counter_decrements_on_disconnect(self):
        from communication.websocket_manager import WebSocketManager

        mgr = WebSocketManager()
        ws = self._make_ws_with_ip("10.0.0.1")
        mgr.check_per_ip_limit(ws, max_per_ip=5)
        mgr.active_connections.add(ws)
        mgr.connection_metadata[ws] = {"client_id": "test"}
        mgr.disconnect(ws)
        assert mgr._per_ip_counts.get("10.0.0.1", 0) == 0


@pytest.mark.unit
class TestAuditLogger:
    """Test audit log skeleton (M-SEC-07)."""

    def test_configure_audit_logger_disabled(self):
        from audit_log import configure_audit_logger

        logger = configure_audit_logger(enabled=False)
        assert logger.name == "canopy.audit"

    def test_crlf_escape(self):
        from audit_log import _escape_crlf

        assert _escape_crlf("hello\r\nworld\t!") == "hello\\r\\nworld\\t!"
        assert _escape_crlf("safe string") == "safe string"

    def test_log_ws_connect_does_not_raise(self):
        from audit_log import configure_audit_logger, log_ws_connect

        configure_audit_logger(enabled=False)
        log_ws_connect("/ws/training", "127.0.0.1", "client-1", origin="http://localhost:8050")

    def test_log_ws_origin_rejected_does_not_raise(self):
        from audit_log import configure_audit_logger, log_ws_origin_rejected

        configure_audit_logger(enabled=False)
        log_ws_origin_rejected("/ws/training", "10.0.0.1", "http://evil.com")

    def test_configure_audit_logger_replaces_only_its_own_handler(self):
        """A second call swaps the handler the first installed and leaves any other on the logger."""
        import logging

        from audit_log import configure_audit_logger

        audit = logging.getLogger("canopy.audit")
        other = logging.NullHandler()
        audit.addHandler(other)
        # What is on the logger before the first call: ``other``, the capture handlers pytest 9 attaches to a logger
        # that does not propagate, and the handler an earlier test's call installed, which the first call replaces.
        present = list(audit.handlers)  # held, so a replaced handler's id is not reused
        before = {id(h) for h in present}
        try:
            configure_audit_logger(mode="12factor")
            first = [h for h in audit.handlers if id(h) not in before]
            kept = [h for h in audit.handlers if id(h) in before]
            configure_audit_logger(mode="12factor", log_format="json")
            second = [h for h in audit.handlers if id(h) not in before]
            assert len(first) == len(second) == 1 and first[0] is not second[0]
            assert other in audit.handlers
            assert [h for h in audit.handlers if id(h) in before] == kept
            assert audit.propagate is False and audit.level == logging.INFO
        finally:
            audit.removeHandler(other)
            configure_audit_logger(enabled=False)

    def test_12factor_audit_event_is_one_marked_stdout_line_and_no_file(self, tmp_path, capsys):
        """LR-90: in 12-factor mode an event is one stdout line marked as audit, in text and in JSON, and no file is opened."""
        from audit_log import configure_audit_logger, log_ws_csrf_rejected

        log_path = tmp_path / "audit" / "audit.log"
        try:
            configure_audit_logger(str(log_path), mode="12factor")
            log_ws_csrf_rejected("/ws/control", "10.0.0.2", "bad\ntoken")
            text_line = [line for line in capsys.readouterr().out.splitlines() if "ws_csrf_rejected" in line]
            configure_audit_logger(str(log_path), mode="12factor", log_format="json")
            log_ws_csrf_rejected("/ws/control", "10.0.0.2", "missing")
            json_line = [line for line in capsys.readouterr().out.splitlines() if "ws_csrf_rejected" in line]
        finally:
            configure_audit_logger(enabled=False)
        assert len(text_line) == 1 and text_line[0].startswith("[audit] [test_ws_security.py: test_12factor_audit_event_is_one_marked_stdout_line_and_no_file:")
        assert len(json_line) == 1
        record = json.loads(json_line[0])
        assert (record["channel"], record["service"], record["logger"]) == ("audit", "juniper-canopy", "canopy.audit")
        assert json.loads(record["message"])["reason"] == "missing"
        assert not log_path.parent.exists()

    def test_custom_audit_file_is_created_by_the_first_event_and_a_failure_never_raises(self, tmp_path, capsys):
        """Custom mode writes the event's JSON to its own file, created by the first event; a file that cannot be written says so once (LR-42)."""
        from audit_log import configure_audit_logger, log_ws_connect

        log_path = tmp_path / "audit" / "audit.log"
        blocked = tmp_path / "blocked"
        blocked.write_text("a file where the audit directory should be")
        try:
            configure_audit_logger(str(log_path), retention_days=30)
            assert not log_path.parent.exists(), "nothing is created at startup"
            log_ws_connect("/ws/training", "127.0.0.1", "client-1", origin="http://localhost:8050")
            event = json.loads(log_path.read_text())
            assert (event["event"], event["client_id"]) == ("ws_connect", "client-1")
            assert "ws_connect" not in capsys.readouterr().out

            configure_audit_logger(str(blocked / "audit.log"))
            log_ws_connect("/ws/training", "127.0.0.1", "client-2")
            log_ws_connect("/ws/training", "127.0.0.1", "client-3")
            err = capsys.readouterr().err
        finally:
            configure_audit_logger(enabled=False)
        assert err.count("cannot write the audit log") == 1
        assert "client-2" in err and "client-3" in err
        assert blocked.read_text() == "a file where the audit directory should be"
