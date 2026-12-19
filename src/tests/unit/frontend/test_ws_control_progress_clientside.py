#!/usr/bin/env python
#####################################################################
# Project:       Juniper
# Sub-Project:   JuniperCanopy
# File Name:     test_ws_control_progress_clientside.py
# Author:        Paul Calnon
# Version:       0.1.0
# Date:          2026-12-14
# Last Modified: 2026-12-19
# License:       MIT License
# Copyright:     Copyright (c) 2024-2026 Paul Calnon
# Description:   The browser side of /ws/control's command_progress
#                frames, run under node: websocket_client.js routes
#                them to the sender, and the training buttons show
#                "still running" and then the command's outcome.
#####################################################################
"""The browser side of ``/ws/control``'s ``command_progress`` frames, run under node on the shipped JavaScript.

The Overtoad's ruling S24-Q3 of 2026-12-13 ("Hybrid, stop always"), which answers R54-Q3 in juniper-ml's Cursor
flood-4 arc (R54-Q3's record: ``notes/JUNIPER_2026-11-06_JUNIPER-ECOSYSTEM_CURSOR-FLOOD-4-DISPOSITION.md`` §8; S24-Q3
itself is quoted in juniper-ml's ``prompts/thread-handoff_automated-prompts/HANDOFF_2026-12-13_flood4-session24-all-27-cursor-prs-landed-rulings-s24-followups-next.md``):

* ``websocket_client.js``: ``send(message, {onProgress})`` routes the command's ``command_progress`` frames to
  ``onProgress`` by ``command_id``. A ``command_response`` with ``code`` ``"timeout"`` rejects as a business answer
  (``transport`` false, so no REST re-send) and keeps the listener for the outcome that follows; any other answer, the
  outcome itself and a closed socket end it. Listeners are bounded.
* ``PHASE_D_TRAINING_BUTTONS_CLIENTSIDE_JS``: a "running" frame and a "timed out" answer show "still running" (a
  ``pending`` action) and keep the button loading; the late outcome replaces it, and any failure releases the button
  (the 8 s sweep is only the backstop now).

What only a browser shows is not tested here: Dash rendering the alert and replacing it, the order of ``set_props``
against the sweep in the renderer's queue, and timers on a congested main thread.

Each case drives the JavaScript by hand, in order, and waits on no timer. Skipped where node is not installed.
"""

from __future__ import annotations

import json
import shutil
import subprocess  # nosec B404 - runs node on a test-authored driver
import sys
from pathlib import Path

import pytest

_SRC = Path(__file__).resolve().parents[3]
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from frontend.dashboard_manager import PHASE_D_TRAINING_BUTTONS_CLIENTSIDE_JS  # noqa: E402

NODE = shutil.which("node") or shutil.which("nodejs")
_WS_CLIENT_JS = _SRC / "frontend" / "assets" / "websocket_client.js"

pytestmark = [pytest.mark.unit, pytest.mark.skipif(NODE is None, reason="node is not installed")]


def _run_node(tmp_path: Path, source: str, scenario: str) -> dict:
    driver = tmp_path / "driver.js"
    driver.write_text(source, encoding="utf-8")
    proc = subprocess.run([NODE, str(driver), scenario], capture_output=True, text=True, timeout=120, check=False)  # nosec B603 - fixed interpreter, test-authored script
    assert proc.returncode == 0, f"node failed:\nstdout={proc.stdout}\nstderr={proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


# ---------------------------------------------------------------------------------------------------------------------
# websocket_client.js: send(message, {onProgress})
# ---------------------------------------------------------------------------------------------------------------------

_CLIENT_SCENARIOS = r"""
class StubSocket { constructor() { this.readyState = 1; this.sent = []; } send(text) { this.sent.push(JSON.parse(text)); } close() {} }
StubSocket.OPEN = 1;
globalThis.WebSocket = StubSocket;
globalThis.window = globalThis;
console.log = function () {}; console.warn = function () {}; console.error = function () {};

function client() {
    const c = new CascorWebSocket('ws://127.0.0.1:9/ws/control', { csrf: false });
    c.ws = new StubSocket(); c.connected = true;
    return c;
}
function listeners(c) { return c._progressListeners ? c._progressListeners.size : null; }
const flush = () => new Promise(function (resolve) { setImmediate(resolve); });
function progress(c, id, status, extra) { c._handleMessage({ type: 'command_progress', data: Object.assign({ command: 'reset', command_id: id, status: status }, extra || {}) }); }
function answer(c, id, status, code) { c._handleMessage({ type: 'command_response', data: { command: 'reset', command_id: id, status: status, code: code, error: status === 'error' ? 'Command timed out after 7.0s' : undefined } }); }

async function run(name) {
    const c = client();
    const seen = [];
    const out = { seen: seen };
    const settle = function (p) { p.then(function () { out.settled = 'resolved'; }, function (e) { out.settled = { code: e.code, transport: e.transport }; }); };
    if (name === 'timeout_then_outcome') {
        settle(c.send({ command: 'reset', command_id: 'a' }, { onProgress: function (d) { seen.push(d.status); } }));
        progress(c, 'a', 'running', { message: 'still running, waiting for reset' });
        answer(c, 'a', 'error', 'timeout');
        await flush();
        out.afterAnswer = listeners(c);
        progress(c, 'a', 'completed', { result: { current_epoch: 0 } });
        out.afterOutcome = listeners(c);
        progress(c, 'a', 'completed');
        progress(c, 'nobody', 'running');
    } else if (name === 'other_answers_end_the_listener') {
        settle(c.send({ command: 'reset', command_id: 'ok' }, { onProgress: function (d) { seen.push('ok:' + d.status); } }));
        answer(c, 'ok', 'success');
        settle(c.send({ command: 'reset', command_id: 'no' }, { onProgress: function (d) { seen.push('no:' + d.status); } }));
        answer(c, 'no', 'error', 'command_failed');
        await flush();
        progress(c, 'ok', 'completed');
        progress(c, 'no', 'completed');
        out.listeners = listeners(c);
    } else if (name === 'a_closed_socket_ends_the_listener') {
        settle(c.send({ command: 'reset', command_id: 'a' }, { onProgress: function (d) { seen.push(d.status); } }));
        answer(c, 'a', 'error', 'timeout');
        await flush();
        c._rejectAllPending('WebSocket disconnected');
        out.listeners = listeners(c);
        progress(c, 'a', 'completed');
    } else if (name === 'listeners_are_bounded') {
        for (let i = 0; i < 40; i++) { c.send({ command: 'reset', command_id: 'c' + i }, { onProgress: function () {} }).catch(function () {}); }
        out.listeners = listeners(c);
        out.oldestKept = c._progressListeners ? c._progressListeners.has('c0') : null;
        out.newestKept = c._progressListeners ? c._progressListeners.has('c39') : null;
    } else if (name === 'send_without_options') {
        settle(c.send({ command: 'reset', command_id: 'a' }));
        answer(c, 'a', 'success');
        await flush();
        out.listeners = listeners(c);
    }
    console.info(JSON.stringify(out));
    process.exit(0);
}
run(process.argv[2]);
"""


def _client_source() -> str:
    raw = _WS_CLIENT_JS.read_text(encoding="utf-8")
    raw = raw[: raw.index("// Create global singleton WebSocket")]  # no singletons, no CSRF fetch
    raw = raw.replace("this.connect();", "/* test: no auto-connect */")
    return raw + "\n" + _CLIENT_SCENARIOS


def _client(tmp_path: Path, scenario: str) -> dict:
    return _run_node(tmp_path, _client_source(), scenario)


def test_a_timed_out_command_keeps_its_listener_until_the_outcome(tmp_path):
    out = _client(tmp_path, "timeout_then_outcome")
    assert out["settled"] == {"code": "timeout", "transport": False}, "a 'timeout' answer is the server's own answer, not a transport failure"
    assert out["afterAnswer"] == 1, "the listener must outlive a 'timeout' answer"
    assert out["seen"] == ["running", "completed"], "the sender hears 'running', then the outcome, and nothing after it"
    assert out["afterOutcome"] == 0


def test_any_other_answer_ends_the_listener(tmp_path):
    out = _client(tmp_path, "other_answers_end_the_listener")
    assert out["seen"] == [] and out["listeners"] == 0


def test_a_closed_socket_ends_the_listener(tmp_path):
    out = _client(tmp_path, "a_closed_socket_ends_the_listener")
    assert out["listeners"] == 0 and out["seen"] == []


def test_listeners_are_bounded(tmp_path):
    out = _client(tmp_path, "listeners_are_bounded")
    assert out["listeners"] == 32
    assert out["oldestKept"] is False and out["newestKept"] is True


def test_send_without_options_still_works(tmp_path):
    """The control: a caller that passes no options is answered as before and leaves no listener behind."""
    out = _client(tmp_path, "send_without_options")
    assert out["settled"] == "resolved"
    assert not out["listeners"]


# ---------------------------------------------------------------------------------------------------------------------
# The training buttons (PHASE_D_TRAINING_BUTTONS_CLIENTSIDE_JS)
# ---------------------------------------------------------------------------------------------------------------------

_BUTTON_SCENARIOS = r"""
globalThis.window = globalThis;
console.log = function () {}; console.warn = function () {}; console.error = function () {};
const NO_UPDATE = { description: 'no_update' };
const writes = [];
let fetches = 0;
globalThis.fetch = function () { fetches += 1; return Promise.resolve({ ok: true, status: 200, text: function () { return Promise.resolve(''); } }); };
window.dash_clientside = {
    no_update: NO_UPDATE,
    callback_context: { triggered: [{ prop_id: 'reset-button.n_clicks', value: 1 }] },
    set_props: function (id, value) { writes.push([id, JSON.parse(JSON.stringify(value.data))]); },
};
let sent = null;
let settle = null;
window.cascorControlWS = {
    connected: true,
    ws: { readyState: 1 },
    constructor: { _uuidv4: function () { return 'cid-1'; } },
    send: function () { sent = Array.prototype.slice.call(arguments); return new Promise(function (resolve, reject) { settle = { resolve: resolve, reject: reject }; }); },
};
const realNow = Date.now;
let fakeNow = null;  // milliseconds; null: the real clock
Date.now = function () { return fakeNow === null ? realNow() : fakeNow; };
const buttons = (__BUTTONS__);
const flush = () => new Promise(function (resolve) { setImmediate(resolve); });
function rejection(code, transport, message) { const e = new Error(message); e.code = code; e.transport = transport; return e; }
function onProgress(data) { const o = sent && sent[1]; if (o && typeof o.onProgress === 'function') { o.onProgress(Object.assign({ command: 'reset', command_id: 'cid-1' }, data)); } }

async function run(name) {
    if (name === 'running_restarts_the_sweep_clock') { fakeNow = 1000000; }
    const clicked = buttons(null, null, null, null, 1, null, {}, null);
    const out = { onProgress: !!(sent && sent[1] && typeof sent[1].onProgress === 'function') };
    if (name === 'running_restarts_the_sweep_clock') {
        out.clickTimestamp = clicked && clicked[1] && clicked[1].reset ? clicked[1].reset.timestamp : null;
        fakeNow += 5000;
        onProgress({ status: 'running', message: 'still running, waiting for reset' });
        out.heldTimestamps = writes.filter(function (w) { return w[0] === 'button-states'; }).map(function (w) { return w[1].reset ? w[1].reset.timestamp : null; });
    } else if (name === 'timeout_then_completed' || name === 'timeout_then_failed') {
        onProgress({ status: 'running', message: 'still running, waiting for reset' });
        settle.reject(rejection('timeout', false, 'Command timed out after 7.0s'));
        await flush();
        if (name === 'timeout_then_completed') { onProgress({ status: 'completed', result: { current_epoch: 0 } }); }
        else { onProgress({ status: 'failed', error: 'the backend refused the reset' }); }
    } else if (name === 'business_rejection') {
        settle.reject(rejection('command_failed', false, 'the backend refused the reset'));
        await flush();
    } else if (name === 'transport_failure') {
        settle.reject(rejection(undefined, true, 'WebSocket disconnected'));
        await flush();
    }
    await flush();
    out.actions = writes.filter(function (w) { return w[0] === 'training-control-action'; }).map(function (w) { return { success: w[1].success, pending: !!w[1].pending, detail: w[1].detail || null }; });
    out.reset = writes.filter(function (w) { return w[0] === 'button-states'; }).map(function (w) { return w[1].reset ? w[1].reset.loading : null; });
    out.fetches = fetches;
    console.info(JSON.stringify(out));
    process.exit(0);
}
run(process.argv[2]);
"""


def _buttons(tmp_path: Path, scenario: str) -> dict:
    return _run_node(tmp_path, _BUTTON_SCENARIOS.replace("__BUTTONS__", PHASE_D_TRAINING_BUTTONS_CLIENTSIDE_JS.strip()), scenario)


_PENDING = {"success": None, "pending": True, "detail": "still running, waiting for reset"}
_STILL_PENDING = {"success": None, "pending": True, "detail": "still running past its budget, waiting for reset"}


def test_a_timed_out_command_shows_still_running_then_its_success(tmp_path):
    out = _buttons(tmp_path, "timeout_then_completed")
    assert out["onProgress"], "the click must register a progress listener"
    assert out["actions"] == [_PENDING, _STILL_PENDING, {"success": True, "pending": False, "detail": None}], "a timed-out answer must read 'still running', never 'failed'"
    assert out["reset"] == [True, True, False], "the button stays loading while the command runs, and its success releases it"
    assert out["fetches"] == 0, "a timed-out command is still running on the server: it must not be re-sent over REST"


def test_a_timed_out_command_that_then_fails_shows_the_real_reason(tmp_path):
    out = _buttons(tmp_path, "timeout_then_failed")
    assert out["actions"] == [_PENDING, _STILL_PENDING, {"success": False, "pending": False, "detail": "the backend refused the reset"}]
    assert out["reset"] == [True, True, False]
    assert out["fetches"] == 0


def test_a_rejected_command_releases_its_button(tmp_path):
    """The sweep now waits 8 s, longer than the command budget: the failure report releases the button itself."""
    out = _buttons(tmp_path, "business_rejection")
    assert out["actions"] == [{"success": False, "pending": False, "detail": "the backend refused the reset"}]
    assert out["reset"] == [False]
    assert out["fetches"] == 0


def test_a_still_running_report_restarts_the_buttons_sweep_clock(tmp_path):
    """The sweep releases a loading button DASHBOARD_TIMEOUT_THRESHOLD after its timestamp: a "running" report stamps the
    button anew, so a command still running past its budget keeps its button until its outcome, not the click's 8 s."""
    out = _buttons(tmp_path, "running_restarts_the_sweep_clock")
    assert out["clickTimestamp"] == 1000.0, "precondition: the click stamped the button with the (stubbed) click time"
    assert out["heldTimestamps"] == [1005.0], "the 'running' report must stamp the held button with its own time"


def test_a_transport_failure_still_falls_back_to_rest(tmp_path):
    """The control: the harness sees a REST re-send when the client would make one."""
    out = _buttons(tmp_path, "transport_failure")
    assert out["fetches"] == 1
