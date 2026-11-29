#!/usr/bin/env python
#####################################################################
# Project:       Juniper
# Sub-Project:   JuniperCanopy
# File Name:     test_sentry_real_init.py
# Author:        Paul Calnon
# Version:       0.1.0
# Date:          2026-11-29
# Last Modified: 2026-11-29
# License:       MIT License
# Copyright:     Copyright (c) 2024-2026 Paul Calnon
# Description:   canopy's configure_sentry initialises the real
#                sentry_sdk on the installed juniper-observability
#                and sentry-sdk, called as the lifespan calls it.
#####################################################################
"""canopy's ``configure_sentry`` initialises the real ``sentry_sdk`` on the installed pair.

R15 of juniper-ml's R-OBS-SC-2 follow-ups. The lifespan (``main.py``) calls ``observability.configure_sentry``,
which calls juniper-observability's, which calls the real ``sentry_sdk.init``. The Sentry tests in
``test_observability.py`` and ``test_observability_coverage.py`` mock ``sentry_sdk.init``, so they check which
options are passed but cannot see the SDK refuse them. Two pairs raise ``TypeError`` at startup once a DSN is
set:

- juniper-observability 0.4.2 on any sentry-sdk 3.x: it passes ``send_default_pii`` and three more options that
  3.0.0 removed;
- juniper-observability 0.4.3 on sentry-sdk below 2.35.0: ``Unknown option 'enable_logs'``.

The floors in ``pyproject.toml`` (``juniper-observability>=0.4.3,<0.5.0``, ``sentry-sdk>=2.35.0,<4``) keep both
out. This test runs the real init, so it fails on either pair.

It runs in a child interpreter because ``sentry_sdk.init`` installs its integrations for the whole process:
FastAPI's and Starlette's patch those classes, which every later test in the session would inherit. The child
starts in ``src/``, the directory ``pythonpath`` names, so it imports this checkout's modules. The DSN names
port 9 on the loopback address, where nothing listens, so anything the SDK sends is refused and reaches no
Sentry project. The child's DSN variables are blank, so nothing in the developer's environment can point it at a
real one, and ``SENTRY_AGENT_HINTS=0`` stops sentry-sdk 2.77.0 and 3.0.1 printing their setup advice when a
coding agent runs the suite.
"""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_DSN = "http://public@127.0.0.1:9/1"
_DSN_VARIABLES = (
    "SENTRY_DSN",
    "SENTRY_SDK_DSN",
    "JUNIPER_CANOPY_SENTRY_DSN",
    "CANOPY_SENTRY_DSN",
    "JUNIPER_CASCOR_SENTRY_DSN",
    "JUNIPER_DATA_SENTRY_DSN",
)
_REPORT_MARKER = "SENTRY-INIT-REPORT "
_SRC_DIR = Path(__file__).resolve().parents[2]

# The lifespan's call, with the settings it reads: ``settings.sentry_dsn`` and
# ``settings.sentry_traces_sample_rate``, under the release canopy reports. A blank
# JUNIPER_CANOPY_SENTRY_DSN keeps ``Settings``' legacy-variable fallback (CANOPY_SENTRY_DSN)
# from replacing the DSN passed here.
_CHILD = """
import json
import sys

import sentry_sdk

from canopy_constants import APP_VERSION
from observability import configure_sentry
from settings import Settings

settings = Settings(sentry_dsn=sys.argv[1])
configure_sentry(settings.sentry_dsn, "juniper-canopy", APP_VERSION, settings.sentry_traces_sample_rate)
client = sentry_sdk.get_client()
report = {
    "active": client.is_active(),
    "dsn": client.options.get("dsn"),
    "release": client.options.get("release"),
    "expected_release": "juniper-canopy@" + APP_VERSION,
    "sentry_sdk": sentry_sdk.VERSION,
}
client.close(timeout=0)
print(MARKER + json.dumps(report), flush=True)
""".replace("MARKER", repr(_REPORT_MARKER))


@pytest.mark.skipif(importlib.util.find_spec("sentry_sdk") is None, reason="sentry-sdk is not installed (the observability extra)")
def test_configure_sentry_initialises_the_installed_sentry_sdk() -> None:
    env = {**os.environ, **dict.fromkeys(_DSN_VARIABLES, ""), "SENTRY_AGENT_HINTS": "0"}
    proc = subprocess.run([sys.executable, "-c", _CHILD, _DSN], cwd=_SRC_DIR, env=env, capture_output=True, text=True, timeout=45, check=False)
    assert proc.returncode == 0, f"configure_sentry did not initialise sentry-sdk (exit {proc.returncode}); the child's stderr ends:\n{proc.stderr[-4000:]}"
    reports = [line.removeprefix(_REPORT_MARKER) for line in proc.stdout.splitlines() if line.startswith(_REPORT_MARKER)]
    assert len(reports) == 1, f"expected one report line, got stdout:\n{proc.stdout[-4000:]}"
    report = json.loads(reports[0])
    assert report["active"] is True, report
    assert report["dsn"] == _DSN, report
    assert report["release"] == report["expected_release"], report
