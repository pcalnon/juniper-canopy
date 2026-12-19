#!/usr/bin/env python
#####################################################################
# Project:       Juniper
# Sub-Project:   JuniperCanopy
# File Name:     test_demo_mode_stop_within_a_step.py
# Author:        Paul Calnon
# Version:       0.1.0
# Date:          2026-12-14
# Last Modified: 2026-12-19
# License:       MIT License
# Copyright:     Copyright (c) 2024-2026 Paul Calnon
# Description:   A demo stop or reset reaches a training candidate at
#                its next optimizer step, and a training thread that
#                outlived its join is never resumed or adopted.
#####################################################################
"""A demo stop or reset reaches a training candidate at its next optimizer step; an outlived thread is never resumed.

The Overtoad's ruling S24-Q3 of 2026-12-13 ("Hybrid, stop always"), which answers R54-Q3 in juniper-ml's Cursor
flood-4 arc (R54-Q3's record: ``notes/JUNIPER_2026-11-06_JUNIPER-ECOSYSTEM_CURSOR-FLOOD-4-DISPOSITION.md`` §8; S24-Q3
itself is quoted in juniper-ml's ``prompts/thread-handoff_automated-prompts/HANDOFF_2026-12-13_flood4-session24-all-27-cursor-prs-landed-rulings-s24-followups-next.md``):

1. ``MockCascorNetwork.train_candidate_pool`` hands its stop check to the candidate, which checks it at every optimizer
   step. Before, the pool checked it only between candidates, so a stop or reset waited for the rest of the running
   candidate, up to the whole 5.0 s thread join (``BackendConstants.DEMO_THREAD_JOIN_TIMEOUT``). A pool cut short by a
   stop returns ``None``, as a stop between candidates does, so a stopped run never installs that candidate.
2. A training thread that outlives its join (a stall no step check reaches) is never resumed or adopted: the stop flag
   stays set while it runs, and ``start()`` waits for it as a stop does, then refuses if it still runs. Before, the
   reset cleared the flag under the live thread and the next start reused it.

No assertion is about time (ruling 49 of the same arc): a counter of the candidate's optimizer steps sets the stop flag
at a given step, a candidate held OUTSIDE its step loop stands for the stall no check reaches, and the joins are given
0.0 s where they must time out. Every wait is bounded by ``_WAIT``, which only a hang reaches.
"""

from __future__ import annotations

import threading
from typing import Any, Callable, List, Optional

import pytest
import torch

from canopy_constants import BackendConstants, TrainingConstants
from demo_mode import DemoMode

pytestmark = pytest.mark.unit

# The bound on every wait in this file. Nothing here waits on training speed: only a hang reaches it.
_WAIT = 20.0
_STEPS = 200
_STOP_AT = 5


class _StepCounter:
    """Counts the optimizer steps a candidate takes on the calling thread, and runs an action after a given step.

    Only steps on the thread inside ``_train_candidate`` count: a training thread another test left running in this
    process also steps an Adam optimizer, and its steps must not reach this count.
    """

    def __init__(self, monkeypatch: pytest.MonkeyPatch, network: Any) -> None:
        self.steps = 0
        self.action_at: Optional[int] = None
        self.action: Optional[Callable[[], Any]] = None
        self._candidate_thread: Optional[int] = None
        step = torch.optim.Adam.step
        train_candidate = network._train_candidate
        counter = self

        def _step(optimizer, *args, **kwargs):
            result = step(optimizer, *args, **kwargs)
            if counter._candidate_thread == threading.get_ident():
                counter.steps += 1
                if counter.action is not None and counter.steps == counter.action_at:
                    counter.action()
            return result

        def _train_candidate(unit, steps=600, lr=0.01):
            counter._candidate_thread = threading.get_ident()
            try:
                return train_candidate(unit, steps=steps, lr=lr)
            finally:
                counter._candidate_thread = None

        monkeypatch.setattr(torch.optim.Adam, "step", _step)
        monkeypatch.setattr(network, "_train_candidate", _train_candidate)


class _HeldCandidate:
    """Replaces the candidate (same signature) and holds its thread OUTSIDE any step loop until released."""

    def __init__(self) -> None:
        self.entered = threading.Event()
        self._released = threading.Event()
        self.threads: List[threading.Thread] = []

    def __call__(self, unit, steps=600, lr=0.01):
        self.threads.append(threading.current_thread())
        self.entered.set()
        self._released.wait(_WAIT)
        return 0.0

    def release(self) -> None:
        self._released.set()


@pytest.fixture
def demo(monkeypatch):
    monkeypatch.setattr(TrainingConstants, "CANDIDATE_PATIENCE", 10**9)  # a candidate never ends early by itself
    d = DemoMode(update_interval=1.0)
    yield d
    d._stop.set()
    if d.thread is not None:
        d.thread.join(timeout=_WAIT)


# ---------------------------------------------------------------------------------------------------------------------
# A stop reaches the candidate at its next optimizer step
# ---------------------------------------------------------------------------------------------------------------------


def test_a_candidate_stops_at_the_step_after_the_stop(demo, monkeypatch):
    counter = _StepCounter(monkeypatch, demo.network)
    counter.action_at, counter.action = _STOP_AT, demo._stop.set
    result = demo.network.train_candidate_pool(min_correlation=0.0, stop_check=demo._stop.is_set, pool_size=1, candidate_steps=_STEPS)
    assert counter.steps == _STOP_AT, f"the candidate ran {counter.steps} of {_STEPS} steps after the stop at step {_STOP_AT}"
    assert result is None, f"a pool cut short by a stop returned a candidate: {result!r}"


def test_a_candidate_nobody_stops_runs_all_its_steps(demo, monkeypatch):
    """The control for the test above: the counter sees every step, and an unstopped candidate is not cut short."""
    counter = _StepCounter(monkeypatch, demo.network)
    result = demo.network.train_candidate_pool(min_correlation=0.0, stop_check=demo._stop.is_set, pool_size=1, candidate_steps=_STEPS)
    assert counter.steps == _STEPS
    assert result is not None


def test_the_stop_check_is_handed_back_after_each_candidate(demo):
    """The pool's stop check reaches only its own candidates: no candidate trained afterwards sees it."""
    seen = []
    train_candidate = demo.network._train_candidate

    def _train_candidate(unit, steps=600, lr=0.01):
        seen.append(demo.network._candidate_stop_check)
        return train_candidate(unit, steps=steps, lr=lr)

    demo.network._train_candidate = _train_candidate
    demo.network.train_candidate_pool(min_correlation=0.0, stop_check=demo._stop.is_set, pool_size=2, candidate_steps=3)
    assert seen == [demo._stop.is_set, demo._stop.is_set]
    assert demo.network._candidate_stop_check is None


# ---------------------------------------------------------------------------------------------------------------------
# A thread that outlived its join is never resumed or adopted
# ---------------------------------------------------------------------------------------------------------------------


def _held_run(demo: DemoMode, monkeypatch: pytest.MonkeyPatch) -> _HeldCandidate:
    monkeypatch.setattr(TrainingConstants, "OUTPUT_RETRAIN_STEPS", 50)  # reach cascade growth in milliseconds
    held = _HeldCandidate()
    monkeypatch.setattr(demo.network, "_train_candidate", held)
    return held


def test_an_outlived_thread_is_neither_resumed_nor_adopted(demo, monkeypatch):
    held = _held_run(demo, monkeypatch)
    completions: List[str] = []
    mark_completed = demo.state_machine.mark_completed
    monkeypatch.setattr(demo.state_machine, "mark_completed", lambda: completions.append(threading.current_thread().name) or mark_completed())
    demo.start()
    old = demo.thread
    assert held.entered.wait(_WAIT), "the run never reached a candidate"
    monkeypatch.setattr(BackendConstants, "DEMO_THREAD_JOIN_TIMEOUT", 0.0)  # every join gives up at once
    try:
        demo.reset()
        assert old.is_alive(), "precondition: the held thread outlived the reset's join"
        assert demo._stop.is_set(), "the stop flag was cleared under a live training thread: it would train on"
        refused = demo.start()
        assert isinstance(refused, dict) and refused.get("ok") is False and refused.get("error"), f"a start adopted the stopping thread: {refused!r}"
        assert demo.thread is old, "a refused start must not replace the thread"
        assert demo._stop.is_set(), "a refused start cleared the stop flag"
    finally:
        held.release()
    old.join(_WAIT)
    assert not old.is_alive()
    assert completions == [], f"the stopped run marked itself completed on {completions}"

    monkeypatch.setattr(BackendConstants, "DEMO_THREAD_JOIN_TIMEOUT", _WAIT)
    held.entered.clear()
    started = demo.start()
    assert started.get("ok") is not False, started
    assert demo.thread is not old and demo.thread.is_alive(), "the next run must train on a new thread"
    assert held.entered.wait(_WAIT), "the next run never reached a candidate"


def test_a_start_waits_for_a_stopping_thread_and_then_trains_on_a_new_one(demo, monkeypatch):
    held = _held_run(demo, monkeypatch)
    demo.start()
    old = demo.thread
    assert held.entered.wait(_WAIT), "the run never reached a candidate"
    monkeypatch.setattr(BackendConstants, "DEMO_THREAD_JOIN_TIMEOUT", 0.0)
    demo.reset()  # its join gives up at once: the held thread is still stopping
    assert old.is_alive() and demo._stop.is_set()

    monkeypatch.setattr(BackendConstants, "DEMO_THREAD_JOIN_TIMEOUT", _WAIT)
    join_entered = threading.Event()
    join_timeouts: List[Optional[float]] = []
    join = old.join

    def _join(timeout=None):
        join_timeouts.append(timeout)
        join_entered.set()
        return join(timeout)

    monkeypatch.setattr(old, "join", _join)
    held.entered.clear()
    outcome: List[Any] = []
    starter = threading.Thread(target=lambda: outcome.append(demo.start()), name="start-during-stop", daemon=True)
    starter.start()
    try:
        assert join_entered.wait(_WAIT), "the start did not wait for the stopping thread"
    finally:
        held.release()
    starter.join(_WAIT)
    # It waits as long as a stop does: a join that gives up at once would refuse a start the thread was about to allow.
    assert join_timeouts == [BackendConstants.DEMO_THREAD_JOIN_TIMEOUT] and join_timeouts[0] > 0, join_timeouts
    assert outcome and outcome[0].get("ok") is not False, f"the start was refused although the thread stopped: {outcome!r}"
    assert not old.is_alive()
    assert demo.thread is not old and demo.thread.is_alive(), "the start must train on a new thread"
    assert held.entered.wait(_WAIT), "the new run never reached a candidate"


def test_a_start_on_a_live_run_that_is_not_stopping_does_not_wait_for_it(demo, monkeypatch):
    """Only a thread that was told to stop is waited for: a start while a healthy run trains goes on at once, as before."""
    held = _held_run(demo, monkeypatch)
    demo.start()
    old = demo.thread
    assert held.entered.wait(_WAIT), "the run never reached a candidate"
    monkeypatch.setattr(BackendConstants, "DEMO_THREAD_JOIN_TIMEOUT", 0.0)  # a wrongful wait would give up at once and refuse
    join_timeouts: List[Optional[float]] = []
    join = old.join

    def _join(timeout=None):
        join_timeouts.append(timeout)
        return join(timeout)

    monkeypatch.setattr(old, "join", _join)
    try:
        assert not demo._stop.is_set(), "precondition: the run was not told to stop"
        result = demo.start()
        assert join_timeouts == [], f"a start waited for a run nobody stopped: {join_timeouts}"
        assert result.get("ok") is not False, f"a start on a live run was refused: {result!r}"
        assert demo.thread is old, "a start on a live run must keep its thread"
    finally:
        held.release()
