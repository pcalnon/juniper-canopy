#!/usr/bin/env python
#####################################################################
# Project:       Juniper
# Sub-Project:   JuniperCanopy
# File Name:     test_demo_mode_control_serialization.py
# Author:        Paul Calnon
# Version:       0.1.0
# Date:          2026-12-03
# Last Modified: 2026-12-03
# License:       MIT License
# Copyright:     Copyright (c) 2024-2026 Paul Calnon
# Description:   DemoMode runs one control command at a time, and a
#                run stopped or reset during cascade growth is not
#                marked completed.
#####################################################################
"""DemoMode runs one control command at a time; a run stopped or reset during cascade growth is not marked completed.

Ruling 54 of juniper-ml's Cursor flood-4 arc (its record is ``notes/JUNIPER_2026-11-06_JUNIPER-ECOSYSTEM_CURSOR-FLOOD-4-DISPOSITION.md``
§8). ``reset`` moves the state machine to STOPPED first and only then stops and joins the training thread. A START
issued in that window was accepted by the state machine, found the old thread still running and started none. The old
thread, leaving cascade growth through the candidate pool's stop check, then marked the new run COMPLETED at epoch 0
with no metrics. CI's UI lane failed that way in 11 of the 182 attempts that passed or failed between 2026-11-10 and
2026-11-30 (``src/tests/ui/test_ws_silent_poll_liveness.py:285``).

The tests build that overlap instead of waiting for it. ``_CandidateHold`` stands in for the candidate training and
holds a training thread inside its candidate until the test releases it, so the old thread is still running when the
second command arrives, however fast or slow the host is. Every wait is bounded by ``_WAIT``, which only a hang
reaches, except one that is meant to run out: the overlap test keeps the old thread held for ``_HOLD`` once the START
has queued behind the reset, and requires the START to be waiting still, so a lock that stops waiting sooner than
``_HOLD`` fails it.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable, List, Optional

import pytest

from canopy_constants import BackendConstants, TrainingConstants
from demo_mode import DemoMode
from settings import Settings

pytestmark = pytest.mark.unit

# The bound on every wait in this file. Nothing here waits on training speed: only a hang reaches it.
_WAIT = 20.0

# How long the overlap test keeps the old thread held once the START has queued behind the reset: longer than
# /ws/control's command budget for reset (7.0 s), the bound a lock that gave up waiting would most likely be given.
_HOLD = Settings.model_fields["ws_control_stop_timeout"].default + 0.5


def _wait_until(predicate: Callable[[], bool], timeout: float = _WAIT) -> bool:
    """Poll ``predicate`` until it holds or ``timeout`` passes; return its last value."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return predicate()


class _CandidateHold:
    """Stands in for ``MockCascorNetwork._train_candidate`` and holds each training thread inside a candidate.

    A thread waits in its candidate until the test releases it (or ``_WAIT`` passes). A released thread's
    candidates return at once, with a correlation of 0.0: below ``MIN_CANDIDATE_CORRELATION``, so its pool
    installs nothing and returns ``None``, as a pool cut short by a stop does.
    """

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._entered: List[threading.Thread] = []
        self._released: List[threading.Thread] = []
        self._release_all = False

    def __call__(self, unit: dict, steps: int = 600, lr: float = 0.01) -> float:
        me = threading.current_thread()
        with self._cond:
            if me not in self._entered:
                self._entered.append(me)
            self._cond.notify_all()
            self._cond.wait_for(lambda: self._release_all or me in self._released, timeout=_WAIT)
        return 0.0

    def wait_entered(self, thread: Optional[threading.Thread]) -> bool:
        """Wait until ``thread`` is inside a candidate."""
        with self._cond:
            return self._cond.wait_for(lambda: thread in self._entered, timeout=_WAIT)

    def release(self, thread: threading.Thread) -> None:
        with self._cond:
            self._released.append(thread)
            self._cond.notify_all()

    def release_all(self) -> None:
        with self._cond:
            self._release_all = True
            self._cond.notify_all()

    def threads(self) -> List[threading.Thread]:
        with self._cond:
            return list(self._entered)


class _Call:
    """Runs one call on its own thread, as the server runs each control command on a worker thread."""

    def __init__(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
        self.done = threading.Event()
        self.result: Any = None
        self.error: Optional[Exception] = None
        self.thread = threading.Thread(target=self._run, args=(fn, args, kwargs), name=f"test-call-{getattr(fn, '__name__', 'fn')}", daemon=True)

    def _run(self, fn: Callable[..., Any], args: tuple, kwargs: dict) -> None:
        try:
            self.result = fn(*args, **kwargs)
        except Exception as exc:  # recorded for the test's assertions
            self.error = exc
        finally:
            self.done.set()

    def join(self) -> bool:
        """Wait for the call to return; True if it did."""
        self.thread.join(timeout=_WAIT)
        return not self.thread.is_alive()


class _ContendedLock:
    """Wraps the demo's control lock and records that a command had to wait for it."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.contended = threading.Event()

    def acquire(self, blocking: bool = True, timeout: float = -1) -> bool:
        """The lock's own ``acquire``, so the test sees a wait however the demo takes the lock; an unbounded wait ends at ``_WAIT``."""
        if self._inner.acquire(blocking=False):
            return True
        if not blocking:
            return False
        self.contended.set()
        if timeout is not None and timeout >= 0:
            return self._inner.acquire(timeout=timeout)
        if not self._inner.acquire(timeout=_WAIT):
            raise TimeoutError("the control lock was not released")
        return True

    def release(self) -> None:
        self._inner.release()

    def __enter__(self) -> "_ContendedLock":
        self.acquire()
        return self

    def __exit__(self, *exc_info: Any) -> None:
        self.release()


def _observe_control_lock(demo: DemoMode) -> Optional[threading.Event]:
    """Let the test see a command wait for the control lock; ``None`` when the demo has no such lock."""
    inner = getattr(demo, "_control_lock", None)
    if inner is None:
        return None
    observed = _ContendedLock(inner)
    demo._control_lock = observed
    return observed.contended


class _Journal:
    """Records, in order, the state-machine commands and the reset's clearing of the run."""

    def __init__(self, demo: DemoMode, monkeypatch: pytest.MonkeyPatch) -> None:
        self._lock = threading.Lock()
        self.events: List[str] = []
        handle_command = demo.state_machine.handle_command
        reset_state_and_history = demo._reset_state_and_history

        def _handle_command(command):
            accepted = handle_command(command)
            self._add(command.name if accepted else f"{command.name} (refused)")
            return accepted

        def _reset_state_and_history() -> None:
            reset_state_and_history()
            self._add("run cleared")

        monkeypatch.setattr(demo.state_machine, "handle_command", _handle_command)
        monkeypatch.setattr(demo, "_reset_state_and_history", _reset_state_and_history)

    def _add(self, event: str) -> None:
        with self._lock:
            self.events.append(event)


class _Completions:
    """Spies on ``state_machine.mark_completed``: the name of every thread that called it."""

    def __init__(self, demo: DemoMode, monkeypatch: pytest.MonkeyPatch) -> None:
        self.callers: List[str] = []
        mark_completed = demo.state_machine.mark_completed

        def _mark_completed() -> bool:
            self.callers.append(threading.current_thread().name)
            return mark_completed()

        monkeypatch.setattr(demo.state_machine, "mark_completed", _mark_completed)


@pytest.fixture
def held_demo(monkeypatch):
    """A DemoMode whose training threads wait inside their first candidate until the test releases them.

    Yields ``(demo, hold, calls)``; append every ``_Call`` to ``calls`` so the teardown joins it.
    """
    # A reset or stop joins the held thread until the test releases it. Give that join the file's bound instead of
    # the 5 s default, so a stalled runner cannot turn a held thread into a join that timed out.
    monkeypatch.setattr(BackendConstants, "DEMO_THREAD_JOIN_TIMEOUT", _WAIT)
    # These tests are about cascade growth: a 50-step initial output phase reaches it in milliseconds.
    monkeypatch.setattr(TrainingConstants, "OUTPUT_RETRAIN_STEPS", 50)
    demo = DemoMode(update_interval=1.0)
    hold = _CandidateHold()
    monkeypatch.setattr(demo.network, "_train_candidate", hold)
    calls: List[_Call] = []
    yield demo, hold, calls
    # Stop every thread without a control command, so no lock can hold up the teardown.
    demo._stop.set()
    hold.release_all()
    for thread in [call.thread for call in calls] + hold.threads() + [demo.thread]:
        if thread is not None:
            thread.join(timeout=_WAIT)


def _start_and_hold(demo: DemoMode, hold: _CandidateHold) -> threading.Thread:
    """Start a run and return its training thread once it is held inside a candidate of cascade growth."""
    demo.start()
    thread = demo.thread
    assert thread is not None
    assert hold.wait_entered(thread), "the run never reached the candidate pool"
    assert demo.state_machine.is_started()
    return thread


def _call(calls: List[_Call], fn: Callable[..., Any], *args: Any, **kwargs: Any) -> _Call:
    call = _Call(fn, *args, **kwargs)
    calls.append(call)
    call.thread.start()
    return call


def _describe(demo: DemoMode) -> str:
    state = demo.get_current_state()
    return f"fsm={demo.state_machine.get_status().name} epoch={state['current_epoch']} metrics={state['metrics_count']} thread_alive={bool(demo.thread and demo.thread.is_alive())}"


# ---------------------------------------------------------------------------------------------------------------------
# The overlap CI hit: START while a RESET is still joining a thread in the candidate pool
# ---------------------------------------------------------------------------------------------------------------------


def test_start_issued_during_a_reset_waits_for_it_and_then_trains(held_demo, monkeypatch):
    """A START(reset=False) issued while a RESET is joining the old thread runs after the reset and trains a new run."""
    demo, hold, calls = held_demo
    old_thread = _start_and_hold(demo, hold)
    journal = _Journal(demo, monkeypatch)
    contended = _observe_control_lock(demo)

    reset = _call(calls, demo.reset)
    # The reset has moved the state machine to STOPPED and signaled the old thread; it is joining it now.
    assert demo._stop.wait(_WAIT), "the reset never signaled the training thread"
    assert demo.state_machine.is_stopped()

    start = _call(calls, demo.start, reset=False)
    # Release the old thread once the START has either finished or is waiting behind the reset.
    assert _wait_until(lambda: start.done.is_set() or (contended is not None and contended.is_set())), "the START neither returned nor waited for the reset"
    if contended is not None and contended.is_set():
        # It waits for as long as the reset runs, not for a bounded time: the old thread stays held for _HOLD.
        assert not start.done.wait(_HOLD), f"the START stopped waiting while the reset was still joining: {_describe(demo)}"
    hold.release(old_thread)

    assert reset.join() and reset.error is None, f"the reset did not return cleanly: {reset.error!r}"
    assert start.join() and start.error is None, f"the start did not return cleanly: {start.error!r}"
    new_thread = demo.thread
    assert new_thread is not old_thread and new_thread is not None and new_thread.is_alive(), f"the START issued during the RESET started no training thread: {_describe(demo)}"
    assert journal.events == ["RESET", "run cleared", "START"], f"the START did not wait for the reset to finish: {journal.events}"
    assert not old_thread.is_alive()

    # The new run trains: its thread gets through the initial output phase to the candidate pool.
    assert hold.wait_entered(new_thread), f"the new run never reached the candidate pool: {_describe(demo)}"
    assert demo.state_machine.is_started(), _describe(demo)
    assert demo.current_epoch >= 1 and len(demo.metrics_history) >= 1, _describe(demo)


@pytest.mark.parametrize("command", ["start", "stop", "pause", "resume"])
def test_each_control_command_waits_for_a_running_reset(held_demo, command):
    """No control command runs while a reset is still joining the training thread: it waits for the reset."""
    demo, hold, calls = held_demo
    old_thread = _start_and_hold(demo, hold)
    contended = _observe_control_lock(demo)

    reset = _call(calls, demo.reset)
    assert demo._stop.wait(_WAIT), "the reset never signaled the training thread"
    other = _call(calls, getattr(demo, command))
    assert _wait_until(lambda: other.done.is_set() or (contended is not None and contended.is_set())), f"{command} neither returned nor waited for the reset"
    ran_during_reset = other.done.is_set()
    hold.release(old_thread)

    assert not ran_during_reset, f"{command} ran while the reset was still joining the training thread"
    assert reset.join() and reset.error is None, f"the reset did not return cleanly: {reset.error!r}"
    assert other.join() and other.error is None, f"{command} did not return cleanly: {other.error!r}"


# ---------------------------------------------------------------------------------------------------------------------
# A run stopped or reset during cascade growth is not marked completed
# ---------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("command", ["stop", "reset"])
def test_a_run_stopped_during_cascade_growth_is_not_marked_completed(held_demo, monkeypatch, caplog, command):
    """The training thread leaves cascade growth without calling ``mark_completed`` after a stop or a reset."""
    demo, hold, calls = held_demo
    old_thread = _start_and_hold(demo, hold)
    completions = _Completions(demo, monkeypatch)
    caplog.set_level(logging.INFO, logger="backend.training_state_machine")

    call = _call(calls, getattr(demo, command))
    assert demo._stop.wait(_WAIT), f"{command} never signaled the training thread"
    hold.release(old_thread)
    assert call.join() and call.error is None, f"{command} did not return cleanly: {call.error!r}"
    old_thread.join(timeout=_WAIT)
    assert not old_thread.is_alive()

    assert completions.callers == [], f"a run ended by {command} during cascade growth was marked completed by {completions.callers}"
    messages = [record.getMessage() for record in caplog.records]
    assert any(message.startswith("State transition:") for message in messages), "no state-machine record was captured"
    assert not [m for m in messages if "Invalid transition: mark_completed" in m]
    assert demo.state_machine.is_stopped(), _describe(demo)
    assert demo.is_running is False


# ---------------------------------------------------------------------------------------------------------------------
# Controls: behavior that was already right before the fix, and must stay so
# ---------------------------------------------------------------------------------------------------------------------


def test_a_start_after_the_reset_has_returned_trains(held_demo):
    """A START issued after a RESET has returned starts a new training thread, which trains."""
    demo, hold, calls = held_demo
    old_thread = _start_and_hold(demo, hold)

    reset = _call(calls, demo.reset)
    assert demo._stop.wait(_WAIT), "the reset never signaled the training thread"
    hold.release(old_thread)
    assert reset.join() and reset.error is None, f"the reset did not return cleanly: {reset.error!r}"
    assert demo.state_machine.is_stopped()

    demo.start(reset=False)
    new_thread = demo.thread
    assert new_thread is not old_thread and new_thread is not None
    assert hold.wait_entered(new_thread), f"the new run never reached the candidate pool: {_describe(demo)}"
    assert demo.state_machine.is_started(), _describe(demo)
    assert demo.current_epoch >= 1, _describe(demo)


def test_a_stop_during_cascade_growth_leaves_the_run_stopped(held_demo):
    """A stop during cascade growth ends the run STOPPED, with its thread gone."""
    demo, hold, calls = held_demo
    old_thread = _start_and_hold(demo, hold)

    stop = _call(calls, demo.stop)
    assert demo._stop.wait(_WAIT), "the stop never signaled the training thread"
    hold.release(old_thread)
    assert stop.join() and stop.error is None, f"the stop did not return cleanly: {stop.error!r}"

    assert not old_thread.is_alive()
    assert demo.state_machine.is_stopped(), _describe(demo)
    assert demo.is_running is False


def test_a_run_that_ends_by_itself_in_cascade_growth_is_marked_completed(held_demo, monkeypatch):
    """With no stop, a cascade growth that finds no candidate ends the run, and the run is marked COMPLETED."""
    demo, hold, _calls = held_demo
    completions = _Completions(demo, monkeypatch)
    old_thread = _start_and_hold(demo, hold)

    hold.release(old_thread)  # its candidates now return 0.0, below the threshold, so growth ends by itself
    old_thread.join(timeout=_WAIT)

    assert not old_thread.is_alive()
    assert completions.callers == [old_thread.name]
    assert demo.state_machine.is_completed(), _describe(demo)
    assert demo.is_running is False


# ---------------------------------------------------------------------------------------------------------------------
# The control lock is re-entrant
# ---------------------------------------------------------------------------------------------------------------------


def test_a_control_command_on_a_thread_that_holds_the_control_lock_runs(held_demo):
    """A command issued on a thread that already holds the control lock runs instead of deadlocking."""
    demo, _hold, calls = held_demo

    def _nested() -> None:
        with demo._control_lock:
            demo.reset()

    nested = _call(calls, _nested)
    assert nested.join(), "a control command deadlocked on a thread that already held the control lock"
    assert nested.error is None, repr(nested.error)
    assert demo.state_machine.is_stopped()


# ---------------------------------------------------------------------------------------------------------------------
# The lock covers the whole reset, not only its join
# ---------------------------------------------------------------------------------------------------------------------


def test_a_start_issued_while_the_reset_finishes_waits_for_it(held_demo, monkeypatch):
    """A START issued once the reset has joined the thread and cleared the running flag, while the reset is still
    finishing, waits for it: the lock covers the whole reset, not only its join."""
    demo, hold, calls = held_demo
    old_thread = _start_and_hold(demo, hold)
    finishing = threading.Event()
    proceed = threading.Event()
    update_training_state = demo._update_training_state
    reset = _Call(demo.reset)

    def _held_update(*args: Any, **kwargs: Any) -> None:
        if threading.current_thread() is reset.thread and not proceed.is_set():
            finishing.set()
            proceed.wait(_WAIT)
        update_training_state(*args, **kwargs)

    monkeypatch.setattr(demo, "_update_training_state", _held_update)
    contended = _observe_control_lock(demo)
    calls.append(reset)
    reset.thread.start()
    try:
        assert demo._stop.wait(_WAIT), "the reset never signaled the training thread"
        hold.release(old_thread)
        assert finishing.wait(_WAIT), "the reset never reached its last step"
        assert demo.is_running is False

        start = _call(calls, demo.start, reset=False)
        assert _wait_until(lambda: start.done.is_set() or (contended is not None and contended.is_set())), "the START neither returned nor waited for the reset"
        ran_during_reset = start.done.is_set()
    finally:
        proceed.set()  # a failing run must not leave the reset held until _WAIT

    assert not ran_during_reset, "the START ran while the reset was still finishing"
    assert reset.join() and reset.error is None, f"the reset did not return cleanly: {reset.error!r}"
    assert start.join() and start.error is None, f"the start did not return cleanly: {start.error!r}"
    assert demo.thread is not old_thread and demo.thread is not None and demo.thread.is_alive(), _describe(demo)
