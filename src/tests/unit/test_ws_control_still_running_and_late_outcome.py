#!/usr/bin/env python
#####################################################################
# Project:       Juniper
# Sub-Project:   JuniperCanopy
# File Name:     test_ws_control_still_running_and_late_outcome.py
# Author:        Paul Calnon
# Version:       0.1.0
# Date:          2026-12-14
# Last Modified: 2026-12-19
# License:       MIT License
# Copyright:     Copyright (c) 2024-2026 Paul Calnon
# Description:   /ws/control says "still running" once while a
#                command runs, answers a command that outlived its
#                budget "timed out" and sends its real outcome later,
#                and answers a command that never started as such.
#####################################################################
"""``/ws/control``: "still running" while a command runs, its real outcome after a timed-out answer, and "not started".

The Overtoad's ruling S24-Q3 of 2026-12-13 ("Hybrid, stop always"), which answers R54-Q3 in juniper-ml's Cursor
flood-4 arc (R54-Q3's record: ``notes/JUNIPER_2026-11-06_JUNIPER-ECOSYSTEM_CURSOR-FLOOD-4-DISPOSITION.md`` §8; S24-Q3
itself is quoted in juniper-ml's ``prompts/thread-handoff_automated-prompts/HANDOFF_2026-12-13_flood4-session24-all-27-cursor-prs-landed-rulings-s24-followups-next.md``):

* A command still running at its progress threshold gets ONE ``command_progress`` frame, status ``"running"``
  ("still running, waiting for <command>"), before its ``command_response``.
* A command that outlives its budget is answered ``"Command timed out after <budget>s"`` with ``code`` ``"timeout"``,
  and, since it goes on running in its worker thread, its real outcome follows as a ``command_progress`` frame,
  ``"completed"`` (with its result) or ``"failed"`` (with its error).
* A command whose budget ran out before it STARTED (still waiting for an offload-gate slot or an executor thread) never
  runs: it is answered ``code`` ``"not_started"``, and no outcome follows. Both sides claim the command
  (``main._CommandClaim``): the worker just before running it, the handler once the budget has run out. Such a command
  is never reported "still running": the "running" frame waits until the worker has started the command.
* The handler's whole wait, the threshold included, is the command's budget: what is left after the "running" frame
  is the budget minus the time already spent.
* The dashboard renders a still-running command as an info alert, "Still running, waiting for <command>.", not as
  "<X> failed.", and does not release its button for it.

No assertion is about time (ruling 49 of the same arc: assert where work runs and the order of events). Every command
here is held in its worker thread until the test releases it, so whether a frame has been sent is decided by the
test's order of events, not the host's speed. A budget that must run out before the command starts is set to 0.0 or
1e-9 s, so it has run out by the time the handler checks it. Where the command must have STARTED before its budget runs
out, the budget is one no host reaches (``_UNREACHED_BUDGET``) and the test moves the handler's own clock
(``main.time.monotonic``) to the end of that budget while the handler sends its "running" frame, which it does only
once the command has started (``_spend_the_budget_at_the_running_frame``). Every wait is bounded by ``_WAIT``, which
only a hang reaches.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Callable, Dict, List, Optional

import dash
import pytest

pytestmark = pytest.mark.unit

# The bound on every wait in this file. Nothing here waits on the host's speed: only a hang reaches it.
_WAIT = 20.0
# How many frames a read may skip (the demo run broadcasts state and metrics to every connection) before giving up.
_MAX_FRAMES = 2000
# A budget that has run out by the time the handler checks it, but still lets the progress threshold (0.0) come first.
_SPENT_BUDGET = 1e-9
# A budget no host reaches in real time (longer than _WAIT): only the test's clock (_HandlerClock) spends it.
_UNREACHED_BUDGET = 2 * _WAIT


class _HeldCommand:
    """Stands in for one backend control method: records each call, says it started, and holds until released."""

    def __init__(self, result: Any = None, raises: Optional[BaseException] = None, hold: bool = True) -> None:
        self.result = result
        self.raises = raises
        self.calls: List[str] = []
        self.started = threading.Event()
        self._released = threading.Event()
        if not hold:
            self._released.set()

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        self.calls.append(threading.current_thread().name)
        self.started.set()
        if not self._released.wait(_WAIT):
            # Not TimeoutError: that IS asyncio.TimeoutError, so the handler would take it for its own budget running out.
            raise RuntimeError("the held command was never released")
        if self.raises is not None:
            raise self.raises
        return self.result

    def release(self) -> None:
        self._released.set()


def _is(command_id: str, frame_type: str, status: Optional[str] = None) -> Callable[[Dict[str, Any]], bool]:
    def predicate(frame: Dict[str, Any]) -> bool:
        data = frame.get("data") or {}
        if frame.get("type") != frame_type or data.get("command_id") != command_id:
            return False
        return status is None or data.get("status") == status

    return predicate


def _is_late_outcome(command_id: str) -> Callable[[Dict[str, Any]], bool]:
    return lambda frame: _is(command_id, "command_progress")(frame) and frame["data"].get("status") != "running"


def _read_until(ws, predicate: Callable[[Dict[str, Any]], bool], frames: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Append ``ws``'s frames to ``frames`` until one satisfies ``predicate``, and return that one."""
    for _ in range(_MAX_FRAMES):
        frame = ws.receive_json(timeout=_WAIT)
        frames.append(frame)
        if predicate(frame):
            return frame
    raise AssertionError(f"no matching frame in {_MAX_FRAMES} frames")


def _own(frames: List[Dict[str, Any]], command_id: str) -> List[Dict[str, Any]]:
    return [frame for frame in frames if (frame.get("data") or {}).get("command_id") == command_id]


def _shape(frames: List[Dict[str, Any]]) -> List[tuple]:
    return [(frame["type"], frame["data"].get("status"), frame["data"].get("code")) for frame in frames]


def _skip_connection_message(ws) -> None:
    assert ws.receive_json(timeout=_WAIT).get("type") == "connection_established"


class _HandlerClock:
    """Stands in for ``main.time``: ``monotonic()`` reads a value the test moves; everything else is the real module.

    Only the ``/ws/control`` handler reads ``main.time.monotonic`` (its budget arithmetic); asyncio's own timers keep
    the real clock.
    """

    def __init__(self) -> None:
        self.now = 1000.0
        self.reads: List[float] = []

    def monotonic(self) -> float:
        self.reads.append(self.now)
        return self.now

    def __getattr__(self, name: str) -> Any:
        return getattr(time, name)


def _spend_the_budget_at_the_running_frame(monkeypatch, main_module, budget: float) -> _HandlerClock:
    """Move the handler's clock forward by exactly ``budget`` while it sends its "running" frame.

    The handler sends that frame only once the command has started, and computes what is left of the budget right after
    it; so, when it does, the command has started and the whole budget has been spent, whatever the host's speed.
    """
    clock = _HandlerClock()
    monkeypatch.setattr(main_module, "time", clock)
    send = main_module.websocket_manager.send_personal_message

    async def _send(message, websocket):
        data = message.get("data") or {}
        if message.get("type") == "command_progress" and data.get("status") == "running":
            clock.now += budget
        await send(message, websocket)

    monkeypatch.setattr(main_module.websocket_manager, "send_personal_message", _send)
    return clock


@pytest.fixture
def main_module():
    import main

    return main


# ---------------------------------------------------------------------------------------------------------------------
# "still running, waiting for <command>"
# ---------------------------------------------------------------------------------------------------------------------


def test_a_command_still_running_at_its_threshold_says_so_once_before_its_answer(main_module, monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setitem(main_module._PHASE_D_PROGRESS_AFTER, "reset", 0.0)
    monkeypatch.setitem(main_module._PHASE_D_CONTROL_TIMEOUTS, "reset", _WAIT)  # never reached: the test releases first
    reset = _HeldCommand(result={"current_epoch": 0})
    frames: List[Dict[str, Any]] = []
    with TestClient(main_module.app) as client:
        monkeypatch.setattr(main_module.backend, "reset_training", reset)
        with client.websocket_connect("/ws/control") as ws:
            _skip_connection_message(ws)
            ws.send_json({"command": "reset", "command_id": "still-1"})
            try:
                # The reset is held in its worker thread: this frame can only be the one sent while it runs.
                _read_until(ws, _is("still-1", "command_progress"), frames)
            finally:
                reset.release()
            _read_until(ws, _is("still-1", "command_response"), frames)

    own = _own(frames, "still-1")
    assert _shape(own) == [("command_progress", "running", None), ("command_response", "success", None)]
    assert own[0]["data"]["message"] == "still running, waiting for reset"
    assert own[0]["data"]["command"] == "reset"
    assert len(reset.calls) == 1


def test_a_command_answered_before_its_threshold_gets_no_running_frame(main_module, monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setitem(main_module._PHASE_D_PROGRESS_AFTER, "reset", _WAIT)
    monkeypatch.setitem(main_module._PHASE_D_CONTROL_TIMEOUTS, "reset", 2 * _WAIT)
    reset = _HeldCommand(result={"current_epoch": 0}, hold=False)
    frames: List[Dict[str, Any]] = []
    with TestClient(main_module.app) as client:
        monkeypatch.setattr(main_module.backend, "reset_training", reset)
        with client.websocket_connect("/ws/control") as ws:
            _skip_connection_message(ws)
            ws.send_json({"command": "reset", "command_id": "quick-1"})
            _read_until(ws, _is("quick-1", "command_response"), frames)

    assert _shape(_own(frames, "quick-1")) == [("command_response", "success", None)]


# ---------------------------------------------------------------------------------------------------------------------
# A command that outlives its budget: "timed out", then its real outcome
# ---------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "result, raises, status, error",
    [
        ({"current_epoch": 0}, None, "completed", None),
        ({"ok": False, "error": "the backend refused the reset"}, None, "failed", "the backend refused the reset"),
        (None, RuntimeError("an internal detail that must not reach the client"), "failed", "Command execution failed"),
    ],
    ids=["completed", "refused", "raised"],
)
def test_a_command_past_its_budget_is_answered_timeout_and_its_outcome_follows(main_module, monkeypatch, result, raises, status, error):
    from fastapi.testclient import TestClient

    monkeypatch.setitem(main_module._PHASE_D_PROGRESS_AFTER, "reset", 0.0)
    monkeypatch.setitem(main_module._PHASE_D_CONTROL_TIMEOUTS, "reset", _UNREACHED_BUDGET)
    reset = _HeldCommand(result=result, raises=raises)
    _spend_the_budget_at_the_running_frame(monkeypatch, main_module, _UNREACHED_BUDGET)
    frames: List[Dict[str, Any]] = []
    with TestClient(main_module.app) as client:
        monkeypatch.setattr(main_module.backend, "reset_training", reset)
        with client.websocket_connect("/ws/control") as ws:
            _skip_connection_message(ws)
            ws.send_json({"command": "reset", "command_id": "late-1"})
            try:
                answer = _read_until(ws, _is("late-1", "command_response"), frames)
                # The budget has run out while the command runs: it is answered now, and is still running.
                assert answer["data"]["status"] == "error" and answer["data"].get("code") == "timeout", answer["data"]
                assert "timed out" in answer["data"]["error"]
                assert not any(_is_late_outcome("late-1")(frame) for frame in frames)
            finally:
                reset.release()
            outcome = _read_until(ws, _is_late_outcome("late-1"), frames)

    own = _own(frames, "late-1")
    assert _shape(own) == [("command_progress", "running", None), ("command_response", "error", "timeout"), ("command_progress", status, None)]
    assert outcome["data"]["command"] == "reset"
    assert outcome["data"].get("error") == error
    if result is not None:
        assert outcome["data"].get("result") == result
    assert "internal detail" not in str(outcome)
    assert len(reset.calls) == 1, f"the command ran {len(reset.calls)} times"


def test_the_handlers_whole_wait_is_the_budget(main_module, monkeypatch):
    """The wait before the "running" frame counts against the budget: when the handler's clock says the budget is spent,
    the command is answered "timed out" while it still runs, not given its whole budget again (which would outlast the
    browser's 8 s timer and send it over REST a second time)."""
    from fastapi.testclient import TestClient

    monkeypatch.setitem(main_module._PHASE_D_PROGRESS_AFTER, "reset", 0.0)
    monkeypatch.setitem(main_module._PHASE_D_CONTROL_TIMEOUTS, "reset", _UNREACHED_BUDGET)
    reset = _HeldCommand(result={"current_epoch": 0})
    clock = _spend_the_budget_at_the_running_frame(monkeypatch, main_module, _UNREACHED_BUDGET)
    frames: List[Dict[str, Any]] = []
    with TestClient(main_module.app) as client:
        monkeypatch.setattr(main_module.backend, "reset_training", reset)
        with client.websocket_connect("/ws/control") as ws:
            _skip_connection_message(ws)
            ws.send_json({"command": "reset", "command_id": "budget-1"})
            try:
                # The command is still held: this answer can only be the budget's.
                answer = _read_until(ws, _is("budget-1", "command_response"), frames)
            finally:
                reset.release()
            outcome = _read_until(ws, _is_late_outcome("budget-1"), frames)

    assert answer["data"].get("code") == "timeout", answer["data"]
    assert outcome["data"]["status"] == "completed", "the command must have run to its end after the answer, not failed"
    assert clock.reads[0] == 1000.0 and clock.reads[-1] == 1000.0 + _UNREACHED_BUDGET, "the clock did not move as the test assumes"
    assert len(reset.calls) == 1


# ---------------------------------------------------------------------------------------------------------------------
# A command that never started: "not started", and no outcome ever follows
# ---------------------------------------------------------------------------------------------------------------------


def _answer_then_one_more_command(ws, first_id: str, frames: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Read ``first_id``'s answer, then send a pause and read up to its answer: anything owed for ``first_id`` before
    that answer has been sent by then (order, not time)."""
    answer = _read_until(ws, _is(first_id, "command_response"), frames)
    ws.send_json({"command": "pause", "command_id": "after-" + first_id})
    _read_until(ws, _is("after-" + first_id, "command_response"), frames)
    return answer


def _assert_not_started(answer: Dict[str, Any], frames: List[Dict[str, Any]], first_id: str, command: _HeldCommand) -> None:
    assert answer["data"]["status"] == "error" and answer["data"].get("code") == "not_started", answer["data"]
    assert _shape(_own(frames, first_id)) == [("command_response", "error", "not_started")], "a command that never started was reported as something else first"
    assert "not started" in answer["data"]["error"] and "it was not run" in answer["data"]["error"]
    assert not any(_is_late_outcome(first_id)(frame) for frame in frames), "a command that never started got an outcome"
    assert command.calls == [], "a command answered 'not started' ran"


def test_a_command_canceled_before_it_started_is_answered_not_started(main_module, monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setitem(main_module._PHASE_D_CONTROL_TIMEOUTS, "reset", 0.0)  # canceled before the offload begins
    reset = _HeldCommand(result={"current_epoch": 0}, hold=False)
    pause = _HeldCommand(result={"is_paused": True}, hold=False)
    frames: List[Dict[str, Any]] = []
    with TestClient(main_module.app) as client:
        monkeypatch.setattr(main_module.backend, "reset_training", reset)
        monkeypatch.setattr(main_module.backend, "pause_training", pause)
        with client.websocket_connect("/ws/control") as ws:
            _skip_connection_message(ws)
            ws.send_json({"command": "reset", "command_id": "never-1"})
            answer = _answer_then_one_more_command(ws, "never-1", frames)

    _assert_not_started(answer, frames, "never-1", reset)
    assert len(pause.calls) == 1


def test_a_command_still_waiting_for_a_gate_slot_is_answered_not_started(main_module, monkeypatch):
    """Its progress threshold passes while it waits: it is not running, so it is never reported "still running"."""
    from fastapi.testclient import TestClient

    from backend import admission

    monkeypatch.setitem(main_module._PHASE_D_PROGRESS_AFTER, "reset", 0.0)  # its threshold passes while it waits for a slot
    monkeypatch.setitem(main_module._PHASE_D_CONTROL_TIMEOUTS, "reset", 0.05)
    reset = _HeldCommand(result={"current_epoch": 0}, hold=False)
    pause = _HeldCommand(result={"is_paused": True}, hold=False)
    frames: List[Dict[str, Any]] = []
    with TestClient(main_module.app) as client:
        monkeypatch.setattr(main_module.backend, "reset_training", reset)
        monkeypatch.setattr(main_module.backend, "pause_training", pause)
        monkeypatch.setattr(admission, "_gate", admission._Gate(0))  # no slot ever frees: the reset cannot start
        with client.websocket_connect("/ws/control") as ws:
            _skip_connection_message(ws)
            ws.send_json({"command": "reset", "command_id": "gated-1"})
            answer = _read_until(ws, _is("gated-1", "command_response"), frames)
            monkeypatch.setattr(admission, "_gate", admission._Gate(4))
            ws.send_json({"command": "pause", "command_id": "after-gated-1"})
            _read_until(ws, _is("after-gated-1", "command_response"), frames)

    _assert_not_started(answer, frames, "gated-1", reset)


def test_a_worker_that_reaches_the_command_after_its_answer_does_not_run_it(main_module, monkeypatch):
    """The claim's race: the executor took the job, but the handler's budget ran out before the job claimed it."""
    from fastapi.testclient import TestClient

    from backend import admission

    entered, go_on, returned = threading.Event(), threading.Event(), threading.Event()
    issue = admission._issue

    def _issue_after_the_answer(fn, deadline, *args, **kwargs):
        entered.set()
        assert go_on.wait(_WAIT), "the test never let the worker go on"
        try:
            return issue(fn, deadline, *args, **kwargs)
        finally:
            returned.set()

    monkeypatch.setitem(main_module._PHASE_D_PROGRESS_AFTER, "reset", 0.0)
    monkeypatch.setitem(main_module._PHASE_D_CONTROL_TIMEOUTS, "reset", _SPENT_BUDGET)
    monkeypatch.setattr(admission, "_issue", _issue_after_the_answer)  # the job is in the executor, not yet claimed
    reset = _HeldCommand(result={"current_epoch": 0}, hold=False)
    pause = _HeldCommand(result={"is_paused": True}, hold=False)
    frames: List[Dict[str, Any]] = []
    with TestClient(main_module.app) as client:
        monkeypatch.setattr(main_module.backend, "reset_training", reset)
        monkeypatch.setattr(main_module.backend, "pause_training", pause)
        with client.websocket_connect("/ws/control") as ws:
            _skip_connection_message(ws)
            ws.send_json({"command": "reset", "command_id": "raced-1"})
            try:
                answer = _read_until(ws, _is("raced-1", "command_response"), frames)
            finally:
                go_on.set()
            assert returned.wait(_WAIT), "the worker never finished"
            ws.send_json({"command": "pause", "command_id": "after-raced-1"})
            _read_until(ws, _is("after-raced-1", "command_response"), frames)

    _assert_not_started(answer, frames, "raced-1", reset)


# ---------------------------------------------------------------------------------------------------------------------
# The claim
# ---------------------------------------------------------------------------------------------------------------------


class _TracingLock:
    """A lock that records whether it was held when the claim's owner was read."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.held = False
        self.acquisitions = 0

    def __enter__(self):
        self._lock.acquire()
        self.held = True
        self.acquisitions += 1
        return self

    def __exit__(self, *exc):
        self.held = False
        self._lock.release()
        return False


def test_the_first_claim_decides_and_is_taken_under_the_lock(main_module):
    claim = main_module._CommandClaim()
    lock = _TracingLock()
    claim._lock = lock
    assert claim.claim("worker") is True
    assert claim.claim("worker") is True, "the owner's second claim must still hold"
    assert claim.claim("handler") is False
    assert lock.acquisitions == 3

    other = main_module._CommandClaim()
    assert other.claim("handler") is True
    assert other.claim("worker") is False


# ---------------------------------------------------------------------------------------------------------------------
# The frame, its metrics label, and the dashboard
# ---------------------------------------------------------------------------------------------------------------------


def test_the_progress_frame_carries_what_each_status_needs():
    from communication.websocket_manager import create_command_progress_message

    running = create_command_progress_message("stop", "running", command_id="c-1", elapsed_seconds=2.0)
    assert running["type"] == "command_progress"
    assert running["data"] == {"command": "stop", "status": "running", "command_id": "c-1", "message": "still running, waiting for stop", "elapsed_seconds": 2.0}
    completed = create_command_progress_message("stop", "completed", command_id="c-1", data={"is_running": False})
    assert completed["data"]["result"] == {"is_running": False} and "message" not in completed["data"] and "error" not in completed["data"]
    failed = create_command_progress_message("stop", "failed", command_id="c-1", error="Command execution failed")
    assert failed["data"]["error"] == "Command execution failed" and "result" not in failed["data"]


def _messages_total(metric, **labels) -> float:
    for family in metric.collect():
        for sample in family.samples:
            if sample.name.endswith("_total") and all(sample.labels.get(k) == v for k, v in labels.items()):
                return sample.value
    return 0.0


def test_progress_frames_are_counted_under_their_own_type():
    import observability

    metric = observability._ensure_canopy_metrics()["websocket_messages_total"]
    progress_before = _messages_total(metric, channel="control", type="command_progress")
    other_before = _messages_total(metric, channel="control", type="_other")
    observability.inc_websocket_messages("control", "command_progress")
    assert _messages_total(metric, channel="control", type="command_progress") == progress_before + 1
    assert _messages_total(metric, channel="control", type="_other") == other_before


@pytest.fixture
def dashboard_manager():
    from frontend.dashboard_manager import DashboardManager

    return DashboardManager({"metrics_panel": {}, "network_visualizer": {}, "dataset_plotter": {}, "decision_boundary": {}})


def _alert_text(alert) -> str:
    return "".join(str(getattr(child, "children", child)) for child in alert.children)


def test_a_still_running_command_shows_still_running_until_its_outcome_replaces_it(dashboard_manager):
    pending = {"last": "reset-button", "ts": time.time(), "success": None, "pending": True, "command": "reset", "detail": "still running, waiting for reset"}
    alert = dashboard_manager._surface_training_control_outcome_handler(action=pending)
    assert alert is not None and getattr(alert, "color", None) == "info", f"a still-running command rendered as {alert!r}"
    assert _alert_text(alert) == "Still running, waiting for reset."
    assert getattr(alert, "duration", None) is None, "the still-running alert must stay until the outcome replaces it"

    succeeded = {"last": "reset-button", "ts": time.time(), "success": True, "command": "reset", "transport": "ws"}
    assert dashboard_manager._surface_training_control_outcome_handler(action=succeeded) is None
    failed = {"last": "reset-button", "ts": time.time(), "success": False, "command": "reset", "detail": "the backend refused the reset"}
    replaced = dashboard_manager._surface_training_control_outcome_handler(action=failed)
    assert getattr(replaced, "color", None) == "danger" and "Reset failed." in _alert_text(replaced)


def test_a_still_running_report_does_not_release_the_button(dashboard_manager):
    clicked = time.time() - 0.2
    states = {"reset": {"disabled": True, "loading": True, "timestamp": clicked}}
    pending = {"last": "reset-button", "ts": clicked + 0.1, "success": None, "pending": True, "command": "reset"}
    assert dashboard_manager._handle_button_timeout_and_acks_handler(action=pending, n_intervals=1, button_states=states) is dash.no_update
