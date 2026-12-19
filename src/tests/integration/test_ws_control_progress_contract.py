#!/usr/bin/env python
#####################################################################
# Project:       Juniper
# Sub-Project:   JuniperCanopy
# File Name:     test_ws_control_progress_contract.py
# Author:        Paul Calnon
# Version:       0.1.0
# Date:          2026-12-14
# Last Modified: 2026-12-19
# License:       MIT License
# Copyright:     Copyright (c) 2024-2026 Paul Calnon
# Description:   /ws/control's command_progress contract, through the
#                real demo backend: a reset held in its thread join
#                says "still running", and one past its budget sends
#                its real outcome after the "timed out" answer.
#####################################################################
"""``/ws/control``'s ``command_progress`` contract, through the real demo backend (no backend method is replaced).

The Overtoad's ruling S24-Q3 of 2026-12-13 ("Hybrid, stop always"), which answers R54-Q3 in juniper-ml's Cursor
flood-4 arc (R54-Q3's record: ``notes/JUNIPER_2026-11-06_JUNIPER-ECOSYSTEM_CURSOR-FLOOD-4-DISPOSITION.md`` §8; S24-Q3
itself is quoted in juniper-ml's ``prompts/thread-handoff_automated-prompts/HANDOFF_2026-12-13_flood4-session24-all-27-cursor-prs-landed-rulings-s24-followups-next.md``). The unit tests
(``src/tests/unit/test_ws_control_still_running_and_late_outcome.py``) drive the handler with stand-in backend methods;
these drive a real ``DemoMode`` reset that waits in its thread join, the case the 2.0 s budget used to answer "timed
out". The training thread is held inside a candidate, outside any optimizer step, until the test releases it, so the
reset cannot finish first. Order of events only; every wait is bounded by ``_WAIT``, which only a hang reaches.
"""

from __future__ import annotations

import asyncio
import threading
import time
from types import SimpleNamespace
from typing import Any, Dict, List

import pytest

pytestmark = pytest.mark.integration

_WAIT = 20.0
_MAX_FRAMES = 2000


class _HeldCandidate:
    """Replaces the network's candidate training (same signature) and holds its thread until released."""

    def __init__(self) -> None:
        self.entered = threading.Event()
        self._released = threading.Event()

    def __call__(self, unit, steps=600, lr=0.01):
        self.entered.set()
        self._released.wait(_WAIT)
        return 0.0

    def release(self) -> None:
        self._released.set()


def _read_until(ws, command_id: str, frame_type: str, frames: List[Dict[str, Any]], running: bool = False) -> Dict[str, Any]:
    for _ in range(_MAX_FRAMES):
        frame = ws.receive_json(timeout=_WAIT)
        frames.append(frame)
        data = frame.get("data") or {}
        if frame.get("type") == frame_type and data.get("command_id") == command_id and (data.get("status") == "running") == running:
            return frame
    raise AssertionError(f"no {frame_type} for {command_id} in {_MAX_FRAMES} frames")


class _HandlerClock:
    """Stands in for ``main.time``: ``monotonic()`` (read only by the ``/ws/control`` handler's budget arithmetic)
    returns a value the test moves; everything else is the real module."""

    def __init__(self) -> None:
        self.now = 1000.0

    def monotonic(self) -> float:
        return self.now

    def __getattr__(self, name: str) -> Any:
        return getattr(time, name)


def _own(frames: List[Dict[str, Any]], command_id: str) -> List[tuple]:
    return [(f["type"], f["data"].get("status"), f["data"].get("code")) for f in frames if (f.get("data") or {}).get("command_id") == command_id]


@pytest.fixture
def held_demo_app(monkeypatch):
    """The app with its demo run held inside a candidate of cascade growth: ``client``, ``main``, ``demo``, ``held``."""
    from fastapi.testclient import TestClient

    import main
    from canopy_constants import BackendConstants, TrainingConstants

    monkeypatch.setattr(BackendConstants, "DEMO_THREAD_JOIN_TIMEOUT", _WAIT)  # the reset waits for the held thread
    monkeypatch.setattr(TrainingConstants, "OUTPUT_RETRAIN_STEPS", 50)  # reach cascade growth in milliseconds
    held = _HeldCandidate()
    with TestClient(main.app) as client:
        demo = main.backend._demo
        demo.stop()  # the lifespan auto-started a run: stop it, then start one that the test holds
        monkeypatch.setattr(demo.network, "_train_candidate", held)
        demo.start()
        assert held.entered.wait(_WAIT), "the demo run never reached a candidate"
        try:
            yield SimpleNamespace(client=client, main=main, demo=demo, held=held)
        finally:
            held.release()


def test_a_reset_waiting_on_its_thread_join_says_still_running_then_succeeds(held_demo_app, monkeypatch):
    app = held_demo_app
    monkeypatch.setitem(app.main._PHASE_D_PROGRESS_AFTER, "reset", 0.0)
    monkeypatch.setitem(app.main._PHASE_D_CONTROL_TIMEOUTS, "reset", 2 * _WAIT)
    frames: List[Dict[str, Any]] = []
    with app.client.websocket_connect("/ws/control") as ws:
        assert ws.receive_json(timeout=_WAIT).get("type") == "connection_established"
        ws.send_json({"command": "reset", "command_id": "join-1"})
        try:
            running = _read_until(ws, "join-1", "command_progress", frames, running=True)
        finally:
            app.held.release()
        answer = _read_until(ws, "join-1", "command_response", frames)

    assert _own(frames, "join-1") == [("command_progress", "running", None), ("command_response", "success", None)]
    assert running["data"]["message"] == "still running, waiting for reset"
    assert answer["data"]["result"]["current_epoch"] == 0


def test_a_reset_past_its_budget_sends_its_real_outcome_after_the_timed_out_answer(held_demo_app, monkeypatch):
    app = held_demo_app
    monkeypatch.setitem(app.main._PHASE_D_PROGRESS_AFTER, "reset", 0.0)
    budget = 2 * _WAIT  # never reached in real time: the handler's clock spends it (below)
    monkeypatch.setitem(app.main._PHASE_D_CONTROL_TIMEOUTS, "reset", budget)
    clock = _HandlerClock()
    monkeypatch.setattr(app.main, "time", clock)
    send = app.main.websocket_manager.send_personal_message

    async def _send_once_the_reset_runs(message, websocket):
        # The reset sets the stop flag before it joins the held thread: once it is set, the reset is running. Then the
        # handler's clock moves to the end of the budget, so the budget runs out on a running command whatever the
        # host's speed.
        if message.get("type") == "command_progress" and (message.get("data") or {}).get("status") == "running":
            assert await asyncio.to_thread(app.demo._stop.wait, _WAIT), "the reset never started"
            clock.now += budget
        await send(message, websocket)

    monkeypatch.setattr(app.main.websocket_manager, "send_personal_message", _send_once_the_reset_runs)
    frames: List[Dict[str, Any]] = []
    with app.client.websocket_connect("/ws/control") as ws:
        assert ws.receive_json(timeout=_WAIT).get("type") == "connection_established"
        ws.send_json({"command": "reset", "command_id": "late-1"})
        try:
            answer = _read_until(ws, "late-1", "command_response", frames)
        finally:
            app.held.release()
        outcome = _read_until(ws, "late-1", "command_progress", frames)

    assert answer["data"]["status"] == "error" and answer["data"]["code"] == "timeout", answer["data"]
    assert _own(frames, "late-1") == [("command_progress", "running", None), ("command_response", "error", "timeout"), ("command_progress", "completed", None)]
    assert outcome["data"]["result"]["current_epoch"] == 0
