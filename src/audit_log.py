"""WebSocket audit logger (M-SEC-07; LR-90).

Structured JSON audit events for the WebSocket connection lifecycle, on the
dedicated ``canopy.audit`` logger. It does not propagate and has its own level,
so the application's log level cannot filter an audit event out. In custom mode
the events go to their own file, rotated daily and kept ``retention_days`` days;
in 12-factor mode they go to stdout, one line each, marked ``[audit]`` (text) or
``"channel": "audit"`` (JSON), and no file is opened.
"""

import json
import logging
import os
import re
import sys
import time
from logging.handlers import TimedRotatingFileHandler
from typing import Optional

from juniper_logging import StdoutHandler, TextFormatter
from juniper_observability import JuniperJsonFormatter

_audit_logger: Optional[logging.Logger] = None

# Marks the handlers ``configure_audit_logger`` installed, so a second call replaces them and leaves any other.
_OWNED = "_canopy_audit_handler"


class _AuditFileHandler(TimedRotatingFileHandler):
    """The audit file: opened at the first event, rotated at midnight, and never raising into the caller (LR-42).

    When the file cannot be written, that is said once per process on stderr and the event is written there instead.
    """

    _failed_pid: Optional[int] = None

    def _open(self):
        os.makedirs(os.path.dirname(self.baseFilename) or ".", exist_ok=True)
        return super()._open()

    def handleError(self, record: logging.LogRecord) -> None:
        exc = sys.exc_info()[1]
        if not isinstance(exc, OSError):
            super().handleError(record)
            return
        if self._failed_pid != os.getpid():
            self._failed_pid = os.getpid()
            sys.stderr.write(f"juniper-canopy: cannot write the audit log {self.baseFilename}: {exc}; audit events go to stderr instead\n")
        sys.stderr.write(f"[audit] {record.getMessage()}\n")
        sys.stderr.flush()


# CRLF escape pattern for log injection prevention
_CRLF_RE = re.compile(r"[\r\n\t]")


def _escape_crlf(s: str) -> str:
    """Escape CR, LF, and TAB characters to prevent log injection."""
    return _CRLF_RE.sub(lambda m: repr(m.group(0))[1:-1], s)


def configure_audit_logger(
    # CFG-09 (v7 roadmap §13896): default kept in lockstep with
    # ``Settings.audit_log_path`` in ``settings.py``. The old
    # ``/var/log/canopy/audit.log`` default required root to create the
    # parent dir and crashed non-root deployments at line 51 below
    # (mkdir) or 53-58 (TimedRotatingFileHandler open). Callers that
    # rely on this parameter default rather than passing
    # ``settings.audit_log_path`` explicitly now get the same
    # CWD-relative ``logs/audit.log`` and can be overridden via
    # ``JUNIPER_CANOPY_AUDIT_LOG_PATH``.
    log_path: str = "logs/audit.log",
    retention_days: int = 90,
    enabled: bool = True,
    *,
    mode: str = "custom",
    log_format: str = "text",
) -> logging.Logger:
    """Configure the canopy.audit logger for the process's logging mode.

    Args:
        log_path: Path to the audit log file (custom mode).
        retention_days: Number of daily backups to retain (custom mode).
        enabled: If False, the logger is configured with NullHandler only.
        mode: ``custom`` writes ``log_path``; ``12factor`` writes stdout and opens no file.
        log_format: ``text`` or ``json``, for the 12-factor line. The file holds the event's own JSON either way.

    Calling it again replaces the handler an earlier call installed.

    Returns:
        The configured ``canopy.audit`` logger.
    """
    global _audit_logger
    audit = logging.getLogger("canopy.audit")
    for installed in [h for h in audit.handlers if getattr(h, _OWNED, False)]:
        audit.removeHandler(installed)
        installed.close()

    handler: logging.Handler
    if not enabled:
        handler = logging.NullHandler()
        audit.setLevel(logging.CRITICAL + 1)
    elif mode == "12factor":
        handler = StdoutHandler()
        handler.setFormatter(JuniperJsonFormatter("juniper-canopy", channel="audit") if log_format == "json" else TextFormatter(prefix="[audit] ", one_line=True))
        audit.setLevel(logging.INFO)
    else:
        # delay=True: the file, and its directory, are created by the first event, not at startup.
        handler = _AuditFileHandler(log_path, when="midnight", backupCount=retention_days, encoding="utf-8", delay=True)
        handler.setFormatter(logging.Formatter("%(message)s"))
        audit.setLevel(logging.INFO)
    setattr(handler, _OWNED, True)
    audit.addHandler(handler)
    audit.propagate = False  # Don't forward to root logger
    _audit_logger = audit
    return audit


def _get_audit_logger() -> logging.Logger:
    """Get the audit logger, configuring with NullHandler if not yet set up."""
    global _audit_logger
    if _audit_logger is None:
        _audit_logger = logging.getLogger("canopy.audit")
        if not _audit_logger.handlers:
            _audit_logger.addHandler(logging.NullHandler())
    return _audit_logger


def _emit(event_type: str, **fields) -> None:
    """Emit a structured JSON audit event."""
    entry = {
        "event": event_type,
        "timestamp": time.time(),
        **{k: _escape_crlf(str(v)) if isinstance(v, str) else v for k, v in fields.items()},
    }
    # stacklevel 3: the record names the caller of the ``log_ws_*`` helper (LR-52).
    _get_audit_logger().info(json.dumps(entry, separators=(",", ":")), stacklevel=3)


def log_ws_connect(endpoint: str, client_ip: str, client_id: str, origin: Optional[str] = None) -> None:
    """Log a WebSocket connection event."""
    _emit("ws_connect", endpoint=endpoint, client_ip=client_ip, client_id=client_id, origin=origin or "")


def log_ws_disconnect(endpoint: str, client_ip: str, client_id: str, reason: str = "normal") -> None:
    """Log a WebSocket disconnection event."""
    _emit("ws_disconnect", endpoint=endpoint, client_ip=client_ip, client_id=client_id, reason=reason)


def log_ws_origin_rejected(endpoint: str, client_ip: str, origin: str) -> None:
    """Log a rejected origin."""
    _emit("ws_origin_rejected", endpoint=endpoint, client_ip=client_ip, origin=origin)


def log_ws_rate_limited(endpoint: str, client_ip: str, reason: str = "per_ip_cap") -> None:
    """Log a rate-limited connection."""
    _emit("ws_rate_limited", endpoint=endpoint, client_ip=client_ip, reason=reason)


def log_ws_csrf_rejected(endpoint: str, client_ip: str, reason: str) -> None:
    """Log a CSRF validation failure (M-SEC-02)."""
    _emit("ws_csrf_rejected", endpoint=endpoint, client_ip=client_ip, reason=reason)


def log_ws_command(endpoint: str, client_ip: str, command: str, status: str) -> None:
    """Log a WebSocket control command execution."""
    _emit("ws_command", endpoint=endpoint, client_ip=client_ip, command=command, status=status)
