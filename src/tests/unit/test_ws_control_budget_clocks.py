#!/usr/bin/env python
#####################################################################
# Project:       Juniper
# Sub-Project:   JuniperCanopy
# File Name:     test_ws_control_budget_clocks.py
# Author:        Paul Calnon
# Version:       0.1.0
# Date:          2026-12-14
# Last Modified: 2026-12-19
# License:       MIT License
# Copyright:     Copyright (c) 2024-2026 Paul Calnon
# Description:   The /ws/control budget for stop, pause, resume and
#                reset covers the demo's whole thread join, and no
#                clock that waits for those commands gives up before it.
#####################################################################
"""The ``/ws/control`` budget for stop/pause/resume/reset, and the clocks that must stay in step with it.

The Overtoad's ruling S24-Q3 of 2026-12-13 ("Hybrid, stop always"), which answers R54-Q3 in juniper-ml's Cursor
flood-4 arc (R54-Q3's record: ``notes/JUNIPER_2026-11-06_JUNIPER-ECOSYSTEM_CURSOR-FLOOD-4-DISPOSITION.md`` §8; S24-Q3
itself is quoted in juniper-ml's ``prompts/thread-handoff_automated-prompts/HANDOFF_2026-12-13_flood4-session24-all-27-cursor-prs-landed-rulings-s24-followups-next.md``). The budget
was 2.0 s while a demo stop or reset can wait out the training-thread join (``DEMO_THREAD_JOIN_TIMEOUT``, 5.0 s), so
such a command was answered "Command timed out after 2.0s" and then ran anyway. It is now 7.0 s: the join plus the old
2.0 s. Three other clocks wait for the same commands and none may give up before the server's own answer to a
command it starts on receipt (the POST at the budget, the browser's timer and the sweep above it). A command queued
behind another on the same socket starts its budget only when the server reaches it; that case is not pinned here:

* the browser's timer in ``websocket_client.js`` ``send()``: when it fires first, the command is treated as a
  transport failure and re-sent over REST, so it runs twice;
* ``DashboardConstants.DASHBOARD_POST_TIMEOUT``, the dashboard's server-side POST: it reported a failure for a command
  that then ran;
* ``DashboardConstants.DASHBOARD_TIMEOUT_THRESHOLD``, the button sweep: it released a button whose command was still
  inside its budget.

The "still running" frame's threshold must come before the answer for every command, or the frame is never sent.

Static relations only: no command is run and nothing is timed. The relations between the shipped defaults are read
from the ``Settings`` model's field defaults, so an environment override cannot change them; the two tests that read
``main._PHASE_D_CONTROL_TIMEOUTS`` / ``main._PHASE_D_PROGRESS_AFTER`` read the RUNTIME settings, so a
``JUNIPER_CANOPY_WS_CONTROL_*`` override in the shell fails them.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from canopy_constants import BackendConstants, DashboardConstants
from settings import Settings

pytestmark = pytest.mark.unit

_WS_CLIENT_JS = Path(__file__).resolve().parents[2] / "frontend" / "assets" / "websocket_client.js"

# What the budget must leave beyond one whole join: the reset's own work after the join, and scheduling.
_MARGIN_AFTER_JOIN_S = 1.0
# The browser's timer must leave the server's answer this long to arrive (its own grace re-arm is extra).
_BROWSER_SLACK_MS = 500
_SHORT_COMMANDS = ("stop", "pause", "resume", "reset")


def _default(field: str) -> float:
    return float(Settings.model_fields[field].default)


def _browser_timer_ms_for_short_commands() -> int:
    """The ``else`` branch of ``send()``'s per-command timer: stop, pause, resume and reset."""
    text = _WS_CLIENT_JS.read_text(encoding="utf-8")
    body = text[text.index("send(message") :]
    match = re.search(r"\}\s*else\s*\{\s*perCommandTimeoutMs\s*=\s*(\d+)\s*;", body)
    assert match, "the stop/pause/resume/reset timer was not found in websocket_client.js send()"
    return int(match.group(1))


def test_the_budget_covers_one_whole_demo_join():
    assert _default("ws_control_stop_timeout") >= BackendConstants.DEMO_THREAD_JOIN_TIMEOUT + _MARGIN_AFTER_JOIN_S


def test_each_short_command_gets_the_budget():
    import main

    for command in _SHORT_COMMANDS:
        assert main._PHASE_D_CONTROL_TIMEOUTS[command] == _default("ws_control_stop_timeout"), command


def test_the_browser_gives_up_after_the_servers_answer():
    assert _browser_timer_ms_for_short_commands() >= int(_default("ws_control_stop_timeout") * 1000) + _BROWSER_SLACK_MS


def test_the_dashboard_post_waits_for_the_servers_answer():
    assert DashboardConstants.DASHBOARD_POST_TIMEOUT >= _default("ws_control_stop_timeout")


def test_the_button_sweep_never_releases_a_command_inside_its_budget():
    assert DashboardConstants.DASHBOARD_TIMEOUT_THRESHOLD > _default("ws_control_stop_timeout")


def test_the_still_running_frame_is_due_before_every_answer():
    import main

    assert _default("ws_control_progress_after") == 2.0
    assert set(main._PHASE_D_PROGRESS_AFTER) == {"start", "stop", "pause", "resume", "reset"}
    for command, progress_after in main._PHASE_D_PROGRESS_AFTER.items():
        assert 0.0 <= progress_after < main._PHASE_D_CONTROL_TIMEOUTS[command], command
        # At the shipped defaults every command says "still running" at 2.0 s, where the old budget answered.
        assert progress_after == _default("ws_control_progress_after"), command
