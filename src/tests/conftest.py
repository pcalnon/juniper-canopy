"""
Pytest Configuration and Fixtures

Global fixtures and configuration for the test suite.

Environment Variables for Test Control:
    CASCOR_BACKEND_AVAILABLE: Set to "1" to enable CasCor backend tests
    RUN_SERVER_TESTS: Set to "1" to enable live server tests
    RUN_DISPLAY_TESTS: Set to "1" to enable display/visualization tests
    ENABLE_SLOW_TESTS: Set to "1" to run slow tests (>1s execution)
"""

import atexit
import contextlib
import errno
import json
import logging
import os
import shutil
import socket
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any, Dict

import httpx
import pytest

# CRITICAL: Set demo mode BEFORE any imports of main.py
os.environ["JUNIPER_CANOPY_DEMO_MODE"] = "1"
# CRITICAL: Set JuniperData URL BEFORE any imports (CAN-INT-002: mandatory)
os.environ["JUNIPER_DATA_URL"] = "http://localhost:8100"
# The canopy-specific JUNIPER_CANOPY_JUNIPER_DATA_URL outranks JUNIPER_DATA_URL (settings.py,
# _check_juniper_data_url), so a shell that exports it (.env.prod names http://juniper-data:8100)
# would move every juniper-data request off the URL pinned above.
os.environ.pop("JUNIPER_CANOPY_JUNIPER_DATA_URL", None)
# Disable rate limiting in tests to prevent 429 responses during rapid test execution
os.environ["JUNIPER_CANOPY_RATE_LIMIT_ENABLED"] = "false"
# CRITICAL: Set new-prefix env vars to prevent DeprecationWarnings from
# legacy CASCOR_* variables that may be present in conda activation environment.
os.environ.setdefault("JUNIPER_CANOPY_LOG_LEVEL", os.environ.get("CASCOR_LOG_LEVEL", "DEBUG"))
# The suite logs in custom mode with the console off, into a directory of its own under the repo's ``tmp/``: every
# record goes to this session's file, none to stdout (a background thread logging between two tests would otherwise
# write into pytest's own output), and none under the developer's state directory. pytest's log capture still shows a
# failing test its records. A shell that exports any of the logging variables cannot move the suite's sinks.
_TEST_LOG_ROOT = Path(__file__).resolve().parents[2] / "tmp"
_TEST_LOG_ROOT.mkdir(exist_ok=True)
_TEST_LOG_DIR = tempfile.mkdtemp(prefix="canopy-test-logs-", dir=_TEST_LOG_ROOT)
atexit.register(shutil.rmtree, _TEST_LOG_DIR, ignore_errors=True)
os.environ.update({"JUNIPER_CANOPY_LOG_MODE": "custom", "JUNIPER_CANOPY_LOG_CONSOLE": "false", "JUNIPER_CANOPY_LOG_DIR": _TEST_LOG_DIR})
for _logging_variable in ("JUNIPER_CANOPY_LOG_FORMAT", "JUNIPER_CANOPY_LOG_FILE", "JUNIPER_LOG_LEVEL", "JUNIPER_LOG_FORMAT", "JUNIPER_LOG_CONSOLE", "JUNIPER_LOG_DIR", "JUNIPER_LOG_FILE"):
    os.environ.pop(_logging_variable, None)
# The project-wide mode is 12-factor: tests of juniper-observability's own ``configure_logging`` name other services,
# which would otherwise write files under the developer's state directory.
os.environ["JUNIPER_LOG_MODE"] = "12factor"
os.environ.setdefault("JUNIPER_CANOPY_BACKEND_PATH", os.environ.get("CASCOR_BACKEND_PATH", "../juniper-cascor"))
os.environ.setdefault("JUNIPER_CANOPY_DEMO_UPDATE_INTERVAL", os.environ.get("CASCOR_DEMO_UPDATE_INTERVAL", "1.0"))

# Capture ``CANOPY_API_KEY`` from the inherited environment for the
# ``auth_headers`` fixture, then remove it from ``os.environ`` BEFORE any
# import of ``main`` so the in-process FastAPI test app loads with API key
# authentication disabled. Otherwise the in-process WebSocket tests that use
# ``TestClient.websocket_connect`` get closed with code 4001 "Authentication
# required" whenever the developer happens to have ``CANOPY_API_KEY`` set in
# their shell (e.g., to talk to a real running canopy server).
_CAPTURED_CANOPY_API_KEY: str = os.environ.pop("CANOPY_API_KEY", "").strip()

# Add src directory to Python path IMMEDIATELY (before pytest rewrites imports)
# This MUST happen at module load time, not in fixtures
# Go up 3 levels: conftest.py → tests/ → src/ → project_root/
project_root = Path(__file__).resolve().parent.parent.parent
src_dir = project_root / "src"

print("[src/tests/conftest.py] Initializing...")
print(f"[src/tests/conftest.py] project_root={project_root}")
print(f"[src/tests/conftest.py] src_dir={src_dir}")
print(f"[src/tests/conftest.py] src_dir.exists()={src_dir.exists()}")

if str(src_dir) not in sys.path:
    sys.path.insert(0, str(src_dir))
    os.environ["PYTHONPATH"] = f"{src_dir}:{os.environ.get('PYTHONPATH', '')}"
    print(f"[src/tests/conftest.py] Added {src_dir} to sys.path")
else:
    print(f"[src/tests/conftest.py] {src_dir} already in sys.path")

# Set canopy's logging up once, before any test. The family's loggers set it up at their first record otherwise; a
# first record inside ``caplog.at_level(...)`` would then have its root level undone when that block restores the
# level it found, and every later test would filter at the stdlib default (WARNING).
from logger.logger import CascorLogger  # noqa: E402

CascorLogger.configure()

# Inject stub juniper_data_client into sys.modules when not installed.
# This allows test collection (module-level imports) and fixture patch() calls
# to work in CI environments where the package is not yet on PyPI.
try:
    import juniper_data_client  # noqa: F401
except ImportError:
    import types
    from unittest.mock import MagicMock

    # OBS-WIRE-02 / A.8: stub classes use the public production class
    # names (no leading underscore) so ``type(err).__name__`` matches
    # the closed-set allowlist in
    # ``observability._KNOWN_DATA_CLIENT_ERROR_TYPES``. Previously these
    # were ``_``-prefixed, which made the ``error_type`` label collapse
    # to ``"_other"`` under the new closed-set validation. Local
    # identifiers retain the ``_`` prefix to avoid shadowing real
    # package names if anything ever does both.
    class JuniperDataClientError(Exception):
        pass

    class JuniperDataConfigurationError(JuniperDataClientError):
        pass

    class JuniperDataConnectionError(JuniperDataClientError):
        pass

    class JuniperDataTimeoutError(JuniperDataClientError):
        pass

    class JuniperDataNotFoundError(JuniperDataClientError):
        pass

    class JuniperDataValidationError(JuniperDataClientError):
        pass

    _JuniperDataClientError = JuniperDataClientError
    _JuniperDataConfigurationError = JuniperDataConfigurationError
    _JuniperDataConnectionError = JuniperDataConnectionError
    _JuniperDataTimeoutError = JuniperDataTimeoutError
    _JuniperDataNotFoundError = JuniperDataNotFoundError
    _JuniperDataValidationError = JuniperDataValidationError

    # Use types.ModuleType so __all__ and other module attributes work correctly
    _mock_jdc_exceptions = types.ModuleType("juniper_data_client.exceptions")
    _mock_jdc_exceptions.JuniperDataClientError = _JuniperDataClientError
    _mock_jdc_exceptions.JuniperDataConfigurationError = _JuniperDataConfigurationError
    _mock_jdc_exceptions.JuniperDataConnectionError = _JuniperDataConnectionError
    _mock_jdc_exceptions.JuniperDataTimeoutError = _JuniperDataTimeoutError
    _mock_jdc_exceptions.JuniperDataNotFoundError = _JuniperDataNotFoundError
    _mock_jdc_exceptions.JuniperDataValidationError = _JuniperDataValidationError

    _stub_client_class = MagicMock()

    _mock_jdc_client_mod = types.ModuleType("juniper_data_client.client")
    _mock_jdc_client_mod.JuniperDataClient = _stub_client_class  # type: ignore[attr-defined]

    _mock_jdc = types.ModuleType("juniper_data_client")
    _mock_jdc.JuniperDataClient = _stub_client_class  # type: ignore[attr-defined]
    _mock_jdc.client = _mock_jdc_client_mod  # type: ignore[attr-defined]
    _mock_jdc.exceptions = _mock_jdc_exceptions  # type: ignore[attr-defined]
    _mock_jdc.__version__ = "0.0.0-stub"  # type: ignore[attr-defined]
    # Re-export exception classes at the package root (mirrors real package API)
    _mock_jdc.JuniperDataClientError = _JuniperDataClientError  # type: ignore[attr-defined]
    _mock_jdc.JuniperDataConfigurationError = _JuniperDataConfigurationError  # type: ignore[attr-defined]
    _mock_jdc.JuniperDataConnectionError = _JuniperDataConnectionError  # type: ignore[attr-defined]
    _mock_jdc.JuniperDataTimeoutError = _JuniperDataTimeoutError  # type: ignore[attr-defined]
    _mock_jdc.JuniperDataNotFoundError = _JuniperDataNotFoundError  # type: ignore[attr-defined]
    _mock_jdc.JuniperDataValidationError = _JuniperDataValidationError  # type: ignore[attr-defined]
    _mock_jdc.__all__ = [  # type: ignore[attr-defined]
        "JuniperDataClient",
        "JuniperDataClientError",
        "JuniperDataConfigurationError",
        "JuniperDataConnectionError",
        "JuniperDataNotFoundError",
        "JuniperDataTimeoutError",
        "JuniperDataValidationError",
        "__version__",
    ]

    sys.modules["juniper_data_client"] = _mock_jdc
    sys.modules["juniper_data_client.client"] = _mock_jdc_client_mod
    sys.modules["juniper_data_client.exceptions"] = _mock_jdc_exceptions
    print("[src/tests/conftest.py] juniper_data_client not installed; injected stub into sys.modules")

# Inject stub juniper_cascor_client into sys.modules when not installed.
# This allows lazy imports (e.g., in _update_topology_store_handler) to
# resolve CascorServiceAdapter without the real client package.
try:
    import juniper_cascor_client  # noqa: F401
except ImportError:
    import types
    from unittest.mock import MagicMock

    class _JuniperCascorClientError(Exception):
        pass

    class _JuniperCascorConnectionError(_JuniperCascorClientError):
        pass

    class _JuniperCascorNotFoundError(_JuniperCascorClientError):
        pass

    _mock_jcc_exceptions = types.ModuleType("juniper_cascor_client.exceptions")
    _mock_jcc_exceptions.JuniperCascorClientError = _JuniperCascorClientError
    _mock_jcc_exceptions.JuniperCascorConnectionError = _JuniperCascorConnectionError
    _mock_jcc_exceptions.JuniperCascorNotFoundError = _JuniperCascorNotFoundError

    _mock_jcc_client = types.ModuleType("juniper_cascor_client.client")
    _mock_jcc_client.JuniperCascorClient = MagicMock()

    _mock_jcc = types.ModuleType("juniper_cascor_client")
    _mock_jcc.JuniperCascorClient = MagicMock()  # type: ignore[attr-defined]
    _mock_jcc.JuniperCascorClientError = _JuniperCascorClientError  # type: ignore[attr-defined]
    _mock_jcc.CascorControlStream = MagicMock()  # type: ignore[attr-defined]
    _mock_jcc.CascorTrainingStream = MagicMock()  # type: ignore[attr-defined]
    _mock_jcc.exceptions = _mock_jcc_exceptions  # type: ignore[attr-defined]
    _mock_jcc.client = _mock_jcc_client  # type: ignore[attr-defined]
    _mock_jcc.__version__ = "0.0.0-stub"  # type: ignore[attr-defined]
    _mock_jcc._is_stub = True  # type: ignore[attr-defined]  # marker for tests that need the real package
    _mock_jcc.__path__ = []  # type: ignore[attr-defined]  # make it a package so submodule imports work

    sys.modules["juniper_cascor_client"] = _mock_jcc
    sys.modules["juniper_cascor_client.exceptions"] = _mock_jcc_exceptions
    sys.modules["juniper_cascor_client.client"] = _mock_jcc_client
    # NOTE: Do NOT stub juniper_cascor_client.testing — tests that need
    # FakeCascorClient should skip via pytest.importorskip() when the real
    # package is absent.
    print("[src/tests/conftest.py] juniper_cascor_client not installed; injected stub into sys.modules")


def pytest_configure(config):
    """Configure pytest with custom markers and settings."""
    # Register custom markers
    config.addinivalue_line("markers", "unit: Unit tests (fast, no external dependencies)")
    config.addinivalue_line("markers", "integration: Integration tests (may use DB, files, etc.)")
    config.addinivalue_line("markers", "e2e: End-to-end tests (require full system)")
    config.addinivalue_line("markers", "slow: Slow tests (>1 second)")
    config.addinivalue_line("markers", "requires_cascor: Requires CasCor backend installation")
    config.addinivalue_line("markers", "requires_server: Requires live server running")
    config.addinivalue_line("markers", "requires_display: Requires display for visualization tests")
    config.addinivalue_line("markers", "requires_redis: Tests requiring Redis connection")

    # Display test environment configuration
    print("\n=== Test Environment Configuration ===")
    print(f"CasCor Backend Tests: {'ENABLED' if os.getenv('CASCOR_BACKEND_AVAILABLE') else 'DISABLED (set CASCOR_BACKEND_AVAILABLE=1)'}")
    print(f"Live Server Tests: {'ENABLED' if os.getenv('RUN_SERVER_TESTS') else 'DISABLED (set RUN_SERVER_TESTS=1)'}")

    enabled = os.getenv("RUN_DISPLAY_TESTS") or os.getenv("DISPLAY")
    print(f"Display Tests: {'ENABLED' if enabled else 'DISABLED (set RUN_DISPLAY_TESTS=1)'}")
    print(f"Slow Tests: {'ENABLED' if os.getenv('ENABLE_SLOW_TESTS') else 'DISABLED (set ENABLE_SLOW_TESTS=1)'}")
    print("=" * 40 + "\n")


def pytest_collection_modifyitems(config, items):
    """
    Modify test collection based on environment variables.

    This function automatically skips tests based on markers and environment settings:
    - CasCor backend tests skipped unless CASCOR_BACKEND_AVAILABLE=1
    - Server tests skipped unless RUN_SERVER_TESTS=1
    - Display tests skipped in headless environments unless RUN_DISPLAY_TESTS=1
    - Slow tests skipped unless ENABLE_SLOW_TESTS=1
    """

    # Skip CasCor tests unless explicitly enabled
    if not os.getenv("CASCOR_BACKEND_AVAILABLE"):
        skip_cascor = pytest.mark.skip(reason="CasCor backend not available (set CASCOR_BACKEND_AVAILABLE=1)")
        for item in items:
            if "requires_cascor" in item.keywords:
                item.add_marker(skip_cascor)

    # Skip server tests unless explicitly enabled
    if not os.getenv("RUN_SERVER_TESTS"):
        skip_server = pytest.mark.skip(reason="Server tests disabled (set RUN_SERVER_TESTS=1)")
        for item in items:
            if "requires_server" in item.keywords:
                item.add_marker(skip_server)

    # Skip display tests in headless environments
    if os.getenv("DISPLAY") is None and not os.getenv("RUN_DISPLAY_TESTS"):
        skip_display = pytest.mark.skip(reason="No display available (set RUN_DISPLAY_TESTS=1)")
        for item in items:
            if "requires_display" in item.keywords:
                item.add_marker(skip_display)

    # Skip slow tests unless explicitly enabled
    if not os.getenv("ENABLE_SLOW_TESTS"):
        skip_slow = pytest.mark.skip(reason="Slow tests disabled (set ENABLE_SLOW_TESTS=1)")
        for item in items:
            if "slow" in item.keywords:
                item.add_marker(skip_slow)

    # Skip Cassandra tests when driver is not installed
    try:
        import cassandra  # noqa: F401
    except ImportError:
        skip_cassandra = pytest.mark.skip(reason="Cassandra driver not installed (pip install cassandra-driver)")
        for item in items:
            if "requires_cassandra" in item.keywords:
                item.add_marker(skip_cassandra)

    # Skip Redis tests when library is not installed
    try:
        import redis  # noqa: F401
    except ImportError:
        skip_redis = pytest.mark.skip(reason="Redis library not installed (pip install redis)")
        for item in items:
            if "requires_redis" in item.keywords:
                item.add_marker(skip_redis)


# ===================================================================
# UNIT-LANE NETWORK GUARD
# ===================================================================
# A unit test that connects to whatever listens on the host is not hermetic: it
# passes or fails by host state, and on a developer machine it talks to a LIVE
# service (canopy on :8050, juniper-data on :8100). CI's runner has nothing
# listening there, so the same test is refused in CI and served locally.
#
# While a guarded test runs -- its setup, call and teardown, so the module- and
# session-scoped fixtures it brings up are covered too -- a connect to a Juniper
# service port is refused the way an empty host refuses it (``connect`` raises
# ConnectionRefusedError, ``connect_ex`` returns ECONNREFUSED), and the test is
# then FAILED, even when the code under test swallowed the refusal and fell back.
#
# * Armed for every test the CI unit lane runs (unit/, regression/, contract/,
#   performance/), and for tests marked ``unit`` elsewhere that are not also
#   marked ``integration``. The integration, e2e and ui lanes are unaffected.
# * Disarmed by ``e2e``, ``ui``, ``requires_server`` and ``requires_cascor``
#   (tests that need a live service say so, and are skipped without one).
# * A test's own server bound to port 0 gets an ephemeral port, never a service
#   port, so it keeps working. A test that must connect to a service port it
#   listens on ITSELF opts out with ``@pytest.mark.allow_service_ports``.
# * It sees the connects the pytest process makes through Python's ``socket``
#   module: not a child process, a uvloop/libuv transport or a direct
#   ``_socket.socket.connect`` call. A refusal fails whichever test is running
#   when it happens; one made off the main thread is reported with the thread's
#   name, because a thread or task an earlier test left running can make it.
#
# Fix a refused test by mocking the client or transport as its neighbours do,
# never by opting out. Pinned by src/tests/unit/test_unit_lane_network_guard.py.

# canopy 8050 (and the 8051-8059 E2E legs), juniper-data 8100, juniper-cascor 8200
# (container) / 8201 (host) / 8202, juniper-recurrence 8210 / 8211. The app's own
# requests to juniper-data (its startup probe, /v1/health/ready and the generators
# proxy) never reach a socket in a guarded test: the UNIT-LANE JUNIPER-DATA FAKE
# below answers them at httpx's transport.
SERVICE_PORTS = frozenset({*range(8050, 8060), 8100, 8200, 8201, 8202, 8210, 8211})
_UNIT_LANE_DIRS = frozenset({"unit", "regression", "contract", "performance"})
_UNGUARDED_MARKERS = ("allow_service_ports", "e2e", "ui", "requires_server", "requires_cascor")
_TESTS_ROOT = Path(__file__).resolve().parent


class ServicePortGuard:
    """Refuses, and records, connects to ``SERVICE_PORTS`` while a guarded test runs."""

    ports = SERVICE_PORTS

    def __init__(self) -> None:
        self.armed_for: str | None = None  # node id of the guarded test now running
        self.refused: list[str] = []  # "host:port" (plus " (thread NAME)" off the main thread) refused since the last report
        self.real_connect = socket.socket.connect
        self.real_connect_ex = socket.socket.connect_ex

    @staticmethod
    def applies_to(item) -> bool:
        """Whether the guard is armed for ``item`` (see the section comment)."""
        if any(item.get_closest_marker(name) is not None for name in _UNGUARDED_MARKERS):
            return False
        try:
            in_unit_lane = Path(item.path).resolve().relative_to(_TESTS_ROOT).parts[0] in _UNIT_LANE_DIRS
        except (ValueError, IndexError):
            in_unit_lane = False
        return in_unit_lane or (item.get_closest_marker("unit") is not None and item.get_closest_marker("integration") is None)

    def refuses(self, sock, address) -> bool:
        """Record and refuse ``address`` when armed and it names a service port."""
        if self.armed_for is None or sock.family not in (socket.AF_INET, socket.AF_INET6):
            return False
        if not (isinstance(address, tuple) and len(address) >= 2 and address[1] in self.ports):
            return False
        thread = threading.current_thread()
        self.refused.append(f"{address[0]}:{address[1]}" if thread is threading.main_thread() else f"{address[0]}:{address[1]} (thread {thread.name})")
        return True

    def take(self) -> list[str]:
        """Return and clear the refusals recorded so far; a test that triggers one on purpose claims it here."""
        refused, self.refused = self.refused, []
        return refused

    def flag(self, report) -> None:
        """Fail ``report`` when a connect was refused during its phase, even if the code swallowed the refusal."""
        refused = self.take()
        if not refused:
            return
        message = f"unit-lane network guard: a connect to {', '.join(sorted(set(refused)))}, a Juniper service port, was refused while this test ran (made by this test, or by a thread or task an earlier test left running). A unit test must not reach whatever listens on the host: mock the client or transport, as the neighbouring tests do (src/tests/conftest.py, UNIT-LANE NETWORK GUARD)."
        report.sections.append(("unit-lane network guard", message))
        if hasattr(report, "wasxfail"):
            del report.wasxfail  # an xfail marker must not turn the guard's failure back into a skip (exit 0, junit "skipped")
        if not report.failed:
            report.outcome = "failed"
            report.longrepr = message


_SERVICE_PORT_GUARD = ServicePortGuard()


def _guarded_connect(sock, address):
    if _SERVICE_PORT_GUARD.refuses(sock, address):
        raise ConnectionRefusedError(errno.ECONNREFUSED, f"refused by the unit-lane network guard: {address[0]}:{address[1]} is a Juniper service port (src/tests/conftest.py)")
    return _SERVICE_PORT_GUARD.real_connect(sock, address)


def _guarded_connect_ex(sock, address):
    if _SERVICE_PORT_GUARD.refuses(sock, address):
        return errno.ECONNREFUSED
    return _SERVICE_PORT_GUARD.real_connect_ex(sock, address)


@pytest.fixture(scope="session", autouse=True)
def service_port_guard():
    """Route every socket connect through the guard for the session; yields the guard."""
    with pytest.MonkeyPatch.context() as patcher:
        patcher.setattr(socket.socket, "connect", _guarded_connect)
        patcher.setattr(socket.socket, "connect_ex", _guarded_connect_ex)
        yield _SERVICE_PORT_GUARD


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item, nextitem):
    """Arm the guard (and with it the juniper-data fake) for a guarded test across its setup, call and teardown."""
    _SERVICE_PORT_GUARD.armed_for = item.nodeid if ServicePortGuard.applies_to(item) else None
    _SERVICE_PORT_GUARD.refused.clear()
    _JUNIPER_DATA_FAKE.reset()
    try:
        return (yield)
    finally:
        _SERVICE_PORT_GUARD.armed_for = None


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    """Fail the phase (setup, call or teardown) during which a connect was refused."""
    report = yield
    _SERVICE_PORT_GUARD.flag(report)
    return report


# ===================================================================
# UNIT-LANE JUNIPER-DATA FAKE
# ===================================================================
# The app reaches juniper-data (:8100) through httpx: main.py's lifespan probes it at
# startup and /v1/health/ready probes it again, both through health.probe_dependency,
# and once the startup probe has succeeded /api/dataset/generators asks it for its generator
# list. While a guarded test runs (the guard's arming, above), a request to port 8100
# is answered here, in-process, at httpx's async transport -- the network seam -- and
# never opens a socket. Everything above the seam runs for real: httpx's client,
# probe_dependency's mapping of the answer to a DependencyStatus, the lifespan's
# ``juniper_data_available`` decision, the readiness verdict and the generator fallback.
#
# * The default answer is the one CI's empty runner gives: the connect is refused,
#   which httpx raises as ``ConnectError("All connection attempts failed")``. So a test
#   sees the same juniper-data locally as in CI, whatever listens on the host's :8100.
# * A test that needs another answer takes the ``juniper_data_fake`` fixture:
#   ``answer(200, body)`` serves that response to every request until ``refuse()``, and
#   ``answered`` lists the requests the fake answered, so a test can show that the app
#   really sent one. The answer and the list are reset before every test. A
#   module-scoped ``client`` starts the app before a test's own fixtures run, so a test
#   that needs the startup probe answered differently starts its own app.
# * Only port 8100 is answered, whatever the host. A test's own server on an ephemeral
#   port is reached for real, and what the guard does not arm (the integration, e2e and
#   ui lanes, and a test marked ``allow_service_ports``, ``requires_server`` or
#   ``requires_cascor``) reaches whatever listens on :8100. So a test marked
#   ``allow_service_ports`` must not use a module's shared ``client``: that app's startup
#   probe would reach the host's :8100, and nothing resets the ``juniper_data_available``
#   verdict it leaves. Such a test starts its own app and restores that flag.
# * ``mock_juniper_data_client`` (below) mocks the JuniperDataClient the app builds. A
#   connect to :8100 that reaches a socket any other way is refused, and fails the
#   test, by the guard. Pinned by src/tests/unit/test_unit_lane_juniper_data_fake.py.


class JuniperDataFake:
    """Answers, in-process, the httpx requests a guarded test sends to juniper-data's port (see the section comment)."""

    port = 8100
    refusal = "All connection attempts failed"  # what httpx raises when an empty host refuses the connect

    def __init__(self) -> None:
        self.answered: list[str] = []  # "METHOD URL" of each request answered since the last reset
        self.response: tuple[int, Any] | None = None  # None: refuse the connect, as an empty host does
        self.real_handle_async_request = httpx.AsyncHTTPTransport.handle_async_request

    def intercepts(self, request: httpx.Request) -> bool:
        """Whether ``request`` goes to juniper-data's port while a guarded test runs."""
        return _SERVICE_PORT_GUARD.armed_for is not None and request.url.port == self.port

    def answer(self, status_code: int, body: Any = None) -> None:
        """Serve ``status_code`` (with ``body`` as JSON, when given) to every request from now on."""
        self.response = (status_code, body)

    def refuse(self) -> None:
        """Refuse every request from now on, as an empty host does (the default)."""
        self.response = None

    def reset(self) -> None:
        """Back to the default answer, with nothing answered."""
        self.response = None
        self.answered.clear()

    def respond(self, request: httpx.Request) -> httpx.Response:
        """Record ``request`` and answer it."""
        self.answered.append(f"{request.method} {request.url}")
        if self.response is None:
            raise httpx.ConnectError(self.refusal, request=request)
        status_code, body = self.response
        return httpx.Response(status_code, json=body, request=request)


_JUNIPER_DATA_FAKE = JuniperDataFake()


async def _fake_handle_async_request(transport, request):
    if _JUNIPER_DATA_FAKE.intercepts(request):
        return _JUNIPER_DATA_FAKE.respond(request)
    return await _JUNIPER_DATA_FAKE.real_handle_async_request(transport, request)


@pytest.fixture(scope="session", autouse=True)
def _juniper_data_fake_transport():
    """Route httpx's async transport through the juniper-data fake for the session; yields the fake."""
    with pytest.MonkeyPatch.context() as patcher:
        patcher.setattr(httpx.AsyncHTTPTransport, "handle_async_request", _fake_handle_async_request)
        yield _JUNIPER_DATA_FAKE


@pytest.fixture
def juniper_data_fake(_juniper_data_fake_transport):
    """The unit lane's in-process juniper-data (UNIT-LANE JUNIPER-DATA FAKE), reset after the test as well as before it."""
    yield _juniper_data_fake_transport
    _juniper_data_fake_transport.reset()


# Phase B-pre-a + B-pre-b: WebSocket test infrastructure.
# 1. Injects Origin header on ALL WS connections (M-SEC-01b).
# 2. Auto-sends CSRF auth first-frame on /ws/control connections (M-SEC-02).
# This means every existing and future test gets both fixes automatically.
_WS_TEST_ORIGIN = "http://localhost:8050"
_original_ws_connect = None
_original_ws_receive_json = None


class _CsrfWsSession:
    """Wrapper that sends the CSRF auth first-frame after WS connect."""

    def __init__(self, session, csrf_token):
        self._session = session
        self._csrf_token = csrf_token

    def __enter__(self):
        ws = self._session.__enter__()
        if self._csrf_token:
            ws.send_json({"type": "auth", "csrf_token": self._csrf_token})
        return ws

    def __exit__(self, *args):
        return self._session.__exit__(*args)


@pytest.fixture(scope="session", autouse=True)
def _inject_ws_origin_and_csrf():
    """Inject Origin header + CSRF auth into TestClient.websocket_connect."""
    from starlette.testclient import TestClient

    global _original_ws_connect
    _original_ws_connect = TestClient.websocket_connect

    def _patched_ws_connect(self, url, subprotocols=None, **kwargs):
        # Pop internal-only kwargs before passing to starlette
        skip_csrf = kwargs.pop("_skip_csrf", False)

        headers = kwargs.get("headers", {})
        headers.setdefault("origin", _WS_TEST_ORIGIN)
        kwargs["headers"] = headers
        session = _original_ws_connect(self, url, subprotocols=subprotocols, **kwargs)

        # Phase B-pre-b: auto-send CSRF auth for /ws/control connections
        # Pass _skip_csrf=True to bypass (used by CSRF validation tests)
        if "/ws/control" in url and not skip_csrf:
            try:
                csrf_resp = self.get("/api/csrf")
                csrf_token = csrf_resp.json().get("csrf_token", "")
            except Exception:
                csrf_token = ""
            return _CsrfWsSession(session, csrf_token)

        return session

    TestClient.websocket_connect = _patched_ws_connect
    yield
    TestClient.websocket_connect = _original_ws_connect


# Starlette's WebSocketTestSession.receive_json() does not accept a `timeout`
# kwarg, but several integration tests pass one as a safety net against hangs
# (e.g. `websocket.receive_json(timeout=2.0)`). Monkeypatch the method to
# accept an optional timeout by routing through the test session's BlockingPortal
# with `anyio.fail_after`. This preserves starlette's original behavior when
# no timeout is supplied.
@pytest.fixture(scope="session", autouse=True)
def _inject_ws_receive_json_timeout():
    """Add optional `timeout` kwarg to WebSocketTestSession.receive_json."""
    import json as _json

    import anyio
    from starlette.testclient import WebSocketTestSession

    global _original_ws_receive_json
    _original_ws_receive_json = WebSocketTestSession.receive_json

    def _patched_receive_json(self, mode="text", timeout=None):
        if timeout is None:
            return _original_ws_receive_json(self, mode=mode)

        async def _recv_with_timeout():
            with anyio.fail_after(timeout):
                return await self._send_rx.receive()

        message = self.portal.call(_recv_with_timeout)
        self._raise_on_close(message)
        if mode == "text":
            text = message["text"]
        else:
            text = message["bytes"].decode("utf-8")
        return _json.loads(text)

    WebSocketTestSession.receive_json = _patched_receive_json
    yield
    WebSocketTestSession.receive_json = _original_ws_receive_json


@pytest.fixture(scope="session", autouse=True)
def mock_juniper_data_client():
    """
    Mock JuniperDataClient for all tests.

    Since JUNIPER_DATA_URL is now mandatory (CAN-INT-002), all code paths that
    create datasets go through JuniperDataClient. This fixture provides a mock
    that returns realistic spiral dataset data without requiring a live service.
    """
    from unittest.mock import MagicMock, patch

    import numpy as np

    # Create realistic spiral-like test data
    rng = np.random.RandomState(42)
    n_samples = 200
    n_per_class = n_samples // 2

    # Generate 2D spiral features
    theta = np.linspace(0, 4 * np.pi, n_per_class)
    r = theta / (4 * np.pi)
    x0 = r * np.cos(theta) + rng.randn(n_per_class) * 0.1
    y0 = r * np.sin(theta) + rng.randn(n_per_class) * 0.1
    x1 = -r * np.cos(theta) + rng.randn(n_per_class) * 0.1
    y1 = -r * np.sin(theta) + rng.randn(n_per_class) * 0.1

    X = np.vstack([np.column_stack([x0, y0]), np.column_stack([x1, y1])]).astype(np.float32)
    y_one_hot = np.zeros((n_samples, 2), dtype=np.float32)
    y_one_hot[:n_per_class, 0] = 1.0
    y_one_hot[n_per_class:, 1] = 1.0

    # Train/test split (80/20)
    train_end = int(n_samples * 0.8)

    # Default NPZ data (200-sample, 2-class spiral) used by DemoMode and most tests
    default_npz = {
        "X_full": X,
        "y_full": y_one_hot,
        "X_train": X[:train_end],
        "y_train": y_one_hot[:train_end],
        "X_test": X[train_end:],
        "y_test": y_one_hot[train_end:],
    }

    # Import exception classes (real or stub — both available at this point)
    from juniper_data_client.exceptions import JuniperDataClientError, JuniperDataNotFoundError

    # XREPO-01 / DC-01 (2026-04-24): canonical server-side name is
    # ``"circles"``; ``"circle"`` remains accepted as a legacy alias
    # during the juniper-data-client deprecation window.
    valid_generators = {"spiral", "xor", "circle", "circles", "moon"}
    _created = {}  # dataset_id → creation params

    def _make_npz(n_samples, n_classes, seed=42):
        """Generate NPZ data with the requested sample count and class count."""
        _rng = np.random.RandomState(seed)
        _X = _rng.randn(n_samples, 2).astype(np.float32)
        _y = np.zeros((n_samples, n_classes), dtype=np.float32)
        for i in range(n_samples):
            _y[i, i % n_classes] = 1.0
        _split = int(n_samples * 0.8)
        return {
            "X_full": _X,
            "y_full": _y,
            "X_train": _X[:_split],
            "y_train": _y[:_split],
            "X_test": _X[_split:],
            "y_test": _y[_split:],
        }

    def _create_dataset(*args, **kwargs):
        generator_name = args[0] if args else kwargs.get("generator")
        if generator_name not in valid_generators:
            raise JuniperDataClientError(f"Unknown generator: {generator_name}")
        import uuid as _uuid

        params = args[1] if len(args) > 1 else kwargs.get("params", {}) or {}
        dataset_id = f"mock-dataset-{_uuid.uuid4().hex[:8]}"
        _created[dataset_id] = {"generator": generator_name, "params": params}
        return {"dataset_id": dataset_id, "generator": generator_name}

    def _get_npz_for(dataset_id):
        info = _created.get(dataset_id)
        if info is None:
            raise JuniperDataNotFoundError(f"Dataset not found: {dataset_id}")
        params = info["params"]
        gen = info["generator"]
        # Determine sample count and class count from creation params
        if gen == "spiral":
            n_spirals = int(params.get("n_spirals", 2))
            n_per = int(params.get("n_points_per_spiral", 100))
            return _make_npz(n_spirals * n_per, n_spirals, params.get("seed", 42))
        elif gen == "xor":
            n_pts = int(params.get("n_points", 100))
            return _make_npz(n_pts, 2, params.get("seed", 42))
        elif gen in ("circle", "circles", "moon"):
            n_pts = int(params.get("n_points", 100))
            return _make_npz(n_pts, 2, params.get("seed", 42))
        return dict(default_npz)

    def _download_artifact_npz(dataset_id):
        return _get_npz_for(dataset_id)

    def _download_artifact_bytes(dataset_id):
        import io as _io

        data = _get_npz_for(dataset_id)
        buf = _io.BytesIO()
        np.savez(buf, **data)
        return buf.getvalue()

    def _delete_dataset(dataset_id):
        if dataset_id not in _created:
            raise JuniperDataNotFoundError(f"Dataset not found: {dataset_id}")
        del _created[dataset_id]
        return True

    mock_client_instance = MagicMock()
    mock_client_instance.create_dataset.side_effect = _create_dataset
    mock_client_instance.download_artifact_npz.side_effect = _download_artifact_npz
    mock_client_instance.download_artifact_bytes.side_effect = _download_artifact_bytes
    mock_client_instance.delete_dataset.side_effect = _delete_dataset
    mock_client_instance.health_check.return_value = {"status": "healthy"}
    mock_client_instance.is_ready.return_value = True
    # Expose _created dict for per-test isolation (see _isolate_mock_datasets fixture)
    mock_client_instance._created_datasets = _created
    mock_client_instance.list_generators.return_value = [
        {"name": "spiral"},
        {"name": "xor"},
        {"name": "circles"},
        {"name": "moon"},
    ]

    # Configure context manager protocol so `with JuniperDataClient(...) as client:`
    # returns the configured mock instance, not a new unconfigured MagicMock
    mock_client_instance.__enter__ = MagicMock(return_value=mock_client_instance)
    mock_client_instance.__exit__ = MagicMock(return_value=False)

    mock_client_class = MagicMock(return_value=mock_client_instance)

    with patch("juniper_data_client.client.JuniperDataClient", mock_client_class), patch("juniper_data_client.JuniperDataClient", mock_client_class):
        yield mock_client_instance


@pytest.fixture(autouse=True)
def _isolate_mock_datasets(mock_juniper_data_client):
    """Reset mock dataset state between tests to prevent cross-test pollution.

    The session-scoped mock_juniper_data_client holds a mutable _created dict
    that accumulates state as tests create/delete datasets. Without per-test
    isolation, earlier tests leak dataset entries into later tests.
    """
    created = mock_juniper_data_client._created_datasets
    initial_state = dict(created)
    yield
    created.clear()
    created.update(initial_state)


@pytest.fixture(scope="module")
def client():
    """
    FastAPI test client with demo mode enabled.
    Module-scoped to ensure demo_mode_instance initializes properly.
    """
    from fastapi.testclient import TestClient

    from main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def auth_headers() -> dict:
    """Return an ``X-API-Key`` header dict when ``CANOPY_API_KEY`` was set, else ``{}``.

    Used by ``@pytest.mark.requires_server`` tests so they pass against both
    demo-mode servers (auth disabled, no key needed) and production-config
    servers (auth enabled via ``CANOPY_API_KEY``) without changing the test
    assertions.

    The value is captured at conftest load time (see ``_CAPTURED_CANOPY_API_KEY``)
    because the in-process FastAPI ``TestClient`` requires ``CANOPY_API_KEY`` to
    be absent from ``os.environ`` (otherwise auth turns on and WebSocket tests
    are rejected with code 4001).
    """
    return {"X-API-Key": _CAPTURED_CANOPY_API_KEY} if _CAPTURED_CANOPY_API_KEY else {}


@pytest.fixture
def test_config() -> Dict[str, Any]:
    """
    Provide test configuration dictionary.

    Returns:
        Test configuration with safe defaults
    """
    return {
        "application": {
            "name": "Juniper Canopy Test",
            "version": "1.0.0",
            "environment": "testing",
        },
        "server": {"host": "127.0.0.1", "port": 8050, "debug": False},
        "logging": {
            "console": {"enabled": True, "level": "DEBUG"},
            "file": {"enabled": False, "level": "INFO"},
        },
        "frontend": {"update_interval": 1000, "max_data_points": 1000},
        "backend": {
            "cascor_prototype_path": "../cascor",
            "cache": {"enabled": False, "type": "memory"},
        },
        "communication": {"websocket": {"max_connections": 10, "heartbeat_interval": 30}},
    }


@pytest.fixture
def sample_training_metrics() -> list:
    """
    Generate sample training metrics for testing.

    Returns:
        List of training metric dictionaries
    """
    metrics = []
    metrics.extend(
        {
            "run_id": "test_run_001",
            "timestamp": f"2025-10-14T12:00:{epoch:02d}",
            "epoch": epoch,
            "phase": ("output_training" if epoch % 2 == 0 else "candidate_training"),
            "metrics": {
                "loss": 1.0 / (epoch + 1) + 0.1,
                "accuracy": (epoch / 10) * 0.9,
                "hidden_units": epoch // 2,
                "learning_rate": 0.01,
            },
            "network_topology": {
                "input_units": 2,
                "hidden_units": epoch // 2,
                "output_units": 1,
            },
        }
        for epoch in range(10)
    )
    return metrics


@pytest.fixture
def sample_network_topology() -> Dict[str, Any]:
    """
    Generate sample network topology for testing.

    Returns:
        Network topology dictionary
    """
    return {
        "input_units": 2,
        "hidden_units": 5,
        "output_units": 1,
        "connections": [
            {"from": "input_0", "to": "hidden_0", "weight": 0.5},
            {"from": "input_1", "to": "hidden_0", "weight": -0.3},
            {"from": "input_0", "to": "hidden_1", "weight": 0.7},
            {"from": "input_1", "to": "hidden_1", "weight": 0.2},
            {"from": "hidden_0", "to": "output_0", "weight": 0.8},
            {"from": "hidden_1", "to": "output_0", "weight": -0.4},
        ],
    }


@pytest.fixture
def sample_dataset() -> Dict[str, Any]:
    """
    Generate sample dataset for testing.

    Returns:
        Dataset with inputs and targets
    """
    import numpy as np

    np.random.seed(42)
    n_samples = 100

    # Generate XOR-like dataset
    X = np.random.randn(n_samples, 2)
    y = ((X[:, 0] > 0) ^ (X[:, 1] > 0)).astype(int)

    return {
        "name": "test_dataset",
        "inputs": X.tolist(),
        "targets": y.tolist(),
        "n_samples": n_samples,
        "n_features": 2,
        "n_classes": 2,
    }


@pytest.fixture
def temp_test_directory(tmp_path):
    # sourcery skip: inline-immediately-returned-variable
    """
    Create temporary directory structure for testing.

    Args:
        tmp_path: Pytest temporary path fixture

    Returns:
        Path to temporary test directory
    """
    test_dir = tmp_path / "juniper_canopy_test"
    # test_dir.mkdir(exist_ok=True)

    # Create subdirectories
    # (test_dir / "logs").mkdir(exist_ok=True)
    # (test_dir / "data").mkdir(exist_ok=True)
    # (test_dir / "images").mkdir(exist_ok=True)

    return test_dir


@pytest.fixture
def mock_config_file(tmp_path):
    """
    Create temporary configuration file for testing.

    Args:
        tmp_path: Pytest temporary path fixture

    Returns:
        Path to temporary config file
    """
    config_content = """
application:
    name: "Juniper Canopy Test"
    version: "1.0.0"
    environment: "testing"

server:
    host: "127.0.0.1"
    port: 8050

logging:
    console:
        enabled: true
        level: "DEBUG"
    file:
        enabled: false
"""

    config_file = tmp_path / "test_config.yaml"
    config_file.write_text(config_content)

    return config_file


# ===================================================================
# SETTINGS .env FILE ISOLATION
# ===================================================================
# pydantic-settings' ``Settings`` class is declared with
# ``env_file=".env"``, which makes every ``Settings()`` constructor
# call read the developer's local ``.env`` (gitignored, present only
# on dev machines that have run ``cp .env.example .env``). Regression
# tests that assume "no env var set → field default" — e.g.
# ``test_cfg_09_audit_log_default.py`` uses
# ``monkeypatch.delenv("JUNIPER_CANOPY_AUDIT_LOG_PATH")`` then
# constructs ``Settings()`` and asserts ``audit_log_path`` is the
# baked-in default — silently fail when a developer's local ``.env``
# defines the same variable: pydantic-settings layers .env *under*
# ``os.environ``, so ``delenv`` removes the OS-level value but leaves
# the .env value in effect.
#
# CI never sees this because runner checkouts have no ``.env``. The
# failure mode is local-only. Sibling cascor fix landed in cascor PR
# #309 (2026-05-26); this is the canopy port.
#
# Counterpart regression test:
# ``src/tests/unit/test_env_file_isolation.py``.


@pytest.fixture(scope="session", autouse=True)
def _disable_settings_env_file_for_tests():
    """Stop pydantic-settings from reading a developer's local .env in tests."""
    # Import lazily so this doesn't influence pytest's plugin autoload.
    from settings import Settings, get_settings

    original_env_file = Settings.model_config.get("env_file")
    Settings.model_config["env_file"] = None
    # Drop any cached Settings instance that may have been built from .env
    # before this fixture fired (e.g. via an early import side-effect).
    try:
        get_settings.cache_clear()
    except AttributeError:  # nosec B110 - cache attribute is the documented lru_cache API; absence is unexpected but recoverable
        pass
    yield
    Settings.model_config["env_file"] = original_env_file
    try:
        get_settings.cache_clear()
    except AttributeError:  # nosec B110
        pass


# Preserve metrics_layouts.json across test runs (tests create/delete layouts via the real file)
@pytest.fixture(scope="session", autouse=True)
def preserve_metrics_layouts():
    """Backup and restore conf/layouts/metrics_layouts.json so tests don't pollute the working tree."""
    import shutil

    layouts_file = Path(__file__).resolve().parents[2] / "conf" / "layouts" / "metrics_layouts.json"
    backup_file = layouts_file.with_suffix(".json.test-backup")

    if layouts_file.exists():
        shutil.copy2(layouts_file, backup_file)

    yield

    if backup_file.exists():
        shutil.copy2(backup_file, layouts_file)
        backup_file.unlink()


# Test data directory management
@pytest.fixture(scope="session", autouse=True)
def ensure_test_data_directory():
    """Ensure test data directory exists."""
    test_data_dir = Path(__file__).parent / "data"
    # test_data_dir.mkdir(exist_ok=True)

    # Create sample data files if they don't exist
    sample_metrics_file = test_data_dir / "sample_metrics.json"
    if not sample_metrics_file.exists():
        sample_data = {"metrics": [{"epoch": i, "loss": 1.0 / (i + 1), "accuracy": (i / 100) * 0.9} for i in range(100)]}
        with open(sample_metrics_file, "w") as f:
            json.dump(sample_data, f, indent=2)

    return test_data_dir


# Singleton reset for test isolation
def _stop_demo_instance(instance):
    """Stop a DemoMode instance, handling expected teardown errors."""
    if instance is not None:
        try:
            instance.stop()
        except (RuntimeError, AttributeError) as exc:
            # RuntimeError: thread not started or already stopped
            # AttributeError: partially-initialized instance missing state_machine/thread
            import logging

            logging.getLogger(__name__).debug("Ignoring expected error stopping DemoMode during test teardown: %s", exc)


def _reset_all_singletons():
    """Reset all singleton instances to ensure test isolation.

    Uses direct attribute access (no hasattr guards) so renamed internals
    cause an immediate AttributeError rather than silently skipping the reset.
    """
    with contextlib.suppress(ImportError):
        import config_manager as config_manager_module
        import demo_mode as demo_mode_module
        from settings import get_settings

        # Reset Settings cache (lru_cache)
        get_settings.cache_clear()

        # Reset ConfigManager module-level singleton
        # (ConfigManager uses a module-level _config_instance, not a class attr)
        config_manager_module._config_instance = None

        # Reset DemoMode module-level singleton used by get_demo_mode()
        _stop_demo_instance(demo_mode_module._demo_instance)
        demo_mode_module._demo_instance = None

    # Reset security singletons
    with contextlib.suppress(ImportError):
        from security import reset_security_state

        reset_security_state()

    # The outbound keys refused by name (#683 validation): a refusal one test records must
    # not surface as a boot WARNING in the next.
    with contextlib.suppress(ImportError):
        from secrets_util import reset_outbound_key_findings

        reset_outbound_key_findings()

    # Reset the recorded model selection (N5). ``POST /api/model/select`` writes
    # ``main.current_nn_model`` and several tests select Recurrence over the demo backend
    # without restoring it; since the start paths refuse a selection the live backend does not
    # serve, a leaked "recurrence" would 409 every later ``/api/train/start`` in the session.
    # Only when ``main`` is already imported -- this must not import the app into unit tests
    # that never touch it.
    main_module = sys.modules.get("main")
    if main_module is not None:
        main_module.current_nn_model = None
        # W1.7: the versions the model services last reported. A refresh one test lands must not hand the next a
        # ``version`` in its ``/api/selection`` payload; a refresh still in flight is simply forgotten here.
        main_module._reported_models = None
        main_module._model_version_refresh = None

    # Reset callback context adapter
    with contextlib.suppress(ImportError):
        from frontend.callback_context import CallbackContextAdapter

        CallbackContextAdapter.reset_instance()


@pytest.fixture(autouse=True)
def reset_singletons():
    """Reset singleton instances before and after each test for proper isolation."""
    _reset_all_singletons()
    yield
    _reset_all_singletons()


# Fake backend root fixture for testing CasCor integration
@pytest.fixture
def fake_backend_root(tmp_path):
    """
    Create a fake CasCor backend directory structure for testing.

    This fixture supports testing against different backend versions and
    configurations without requiring a real CasCor installation.

    Returns:
        Path to the fake backend root directory
    """
    backend_root = tmp_path / "cascor"
    src_dir = backend_root / "src"
    # src_dir.mkdir(parents=True, exist_ok=True)

    # Create minimal cascade_correlation module structure
    cc_module = src_dir / "cascade_correlation"
    # cc_module.mkdir(exist_ok=True)

    # Create __init__.py files
    (cc_module / "__init__.py").write_text("# Fake cascade_correlation module\n")

    # Create fake cascade_correlation.py
    cc_py = cc_module / "cascade_correlation.py"
    cc_py.write_text("""
class CascadeCorrelationNetwork:
    '''Fake CasCor network for testing'''
    def __init__(self, config=None):
        self.config = config
        self.hidden_units = []

class TrainingResults:
    '''Fake training results for testing'''
    def __init__(self):
        self.metrics = []
""")

    # Create fake config module
    config_module = cc_module / "cascade_correlation_config"
    # config_module.mkdir(exist_ok=True)
    (config_module / "__init__.py").write_text("# Fake config module\n")
    (config_module / "cascade_correlation_config.py").write_text("""
class CascadeCorrelationConfig:
    '''Fake CasCor config for testing'''
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
""")

    return backend_root


@pytest.fixture(autouse=True)
def _restore_canopy_logging_class_settings():
    """Undo a test's logging class setters, so its mode, directory or level cannot reach the next test."""
    before = dict(CascorLogger._class_settings)
    yield
    root = logging.getLogger()
    setup = CascorLogger._setup
    # A test that set the root logger up itself (the observability tests replace its handlers and its level, under
    # other service names) would leave the family's records filtered, unwritten or written twice for every later test.
    for handler in [h for h in root.handlers if getattr(h, "_juniper_logging_app", "canopy") != "canopy"]:
        root.removeHandler(handler)
        handler.close()
    intact = setup is not None and root.level == setup.level and any(getattr(handler, "_juniper_logging_app", None) == "canopy" for handler in root.handlers)
    if CascorLogger._class_settings != before or not intact:
        CascorLogger._class_settings.clear()
        CascorLogger._class_settings.update(before)
        CascorLogger.configure()


@pytest.fixture
def canopy_log_dir(tmp_path, monkeypatch):
    """Custom-mode logging, console on, into a temporary directory, which is returned. The class settings are restored afterwards.

    A CI runner puts ``tmp_path`` under the system temp directory, where juniper-logging refuses a log directory, so
    that one refusal is lifted, as juniper-logging's own tests do; the interpreter's prefix stays refused.
    """
    monkeypatch.setattr("juniper_logging.sinks._forbidden_roots", lambda: [Path(sys.prefix).resolve()])
    log_dir = tmp_path / "logs"
    CascorLogger.set_mode("custom")
    CascorLogger.set_console(True)
    CascorLogger.set_dir(log_dir)
    return log_dir


# Cleanup
@pytest.fixture(autouse=True)
def cleanup_test_environment():
    """Clean up test environment after each test."""
    yield
    # Cleanup code runs after test
    # Clear any test-specific environment variables
    test_env_vars = [k for k in os.environ if k.startswith(("CASCOR_TEST_", "JUNIPER_CANOPY_TEST_"))]
    for var in test_env_vars:
        del os.environ[var]
