# AGENTS Reference — juniper-canopy

**Project**: juniper-canopy — Real-Time Monitoring Dashboard for Juniper
**Author**: Paul Calnon
**License**: MIT License
**Last Updated**: 2026-11-26

Reference material relocated **verbatim** out of `AGENTS.md` under the shared-session-memory plan
(juniper-ml plan §P5 step e). `AGENTS.md` is loaded into every session; this file is read on demand.
Nothing here was rewritten — each section carries a provenance line naming where it came from.

**Hazards are deliberately NOT here.** Directives whose *non-application destroys work* stay
resident in [`AGENTS.md` § Hazards](../AGENTS.md#hazards-resident--do-not-relocate), because a
pointer only helps an agent that already knows to look.

---

## Table of Contents

- [Architecture Reference](#architecture-reference)
- [Event-loop I/O discipline (X7)](#event-loop-io-discipline-x7)
- [Hierarchy Depth Filter (CAN-020)](#hierarchy-depth-filter-can-020)
- [Topology Node Selection (F-CANOPY-046)](#topology-node-selection-f-canopy-046)
- [Plotly PNG Export (F-CANOPY-047)](#plotly-png-export-f-canopy-047)
- [Sidebar model summary (X11)](#sidebar-model-summary-x11)
- [Constants Reference](#constants-reference)
- [Configuration Reference](#configuration-reference)
- [Test Environment Variables Reference](#test-environment-variables-reference)
- [API and WebSocket Contract Reference](#api-and-websocket-contract-reference)
- [Cascor status cache (X7 slice 1c)](#cascor-status-cache-x7-slice-1c)
- [Replay index contract](#replay-index-contract)
- [Recurrence fit refusal and in-sample scores](#recurrence-fit-refusal-and-in-sample-scores)
- [Recurrence key, restored model, and service version](#recurrence-key-restored-model-and-service-version)
- [Recurrence fit identity, timeouts, and one caller per service](#recurrence-fit-identity-timeouts-and-one-caller-per-service)
- [Start-fresh refusal (F1, F2)](#start-fresh-refusal-f1-f2)
- [Further Reading](#further-reading)

---

## Architecture Reference

Relocated verbatim from `AGENTS.md` (P3 of the shared-session-memory plan) so it is read on demand rather than loaded into every session.

### Directory Structure

```bash
juniper_canopy/
├── conf/                         # Configuration & infrastructure
│   ├── app_config.yaml           # Main application config (YAML layer)
│   ├── layouts/                  # Dashboard layout definitions
│   │   └── metrics_layouts.json  # Metrics panel layout config
│   ├── conda_environment.yaml    # Conda env spec
│   ├── conda_environment_ci.yaml # CI-specific conda env
│   ├── requirements.txt          # Pip dependencies
│   ├── requirements_ci.txt       # CI pip dependencies
│   ├── Dockerfile                # Container image for Juniper Canopy
│   ├── docker-compose.yaml       # Local stack (app + services like Redis)
│   ├── logging_colors.conf       # Color output configuration
│   ├── init.conf                 # Shared shell init for utility scripts
│   └── ... (60+ shell/logging/env configs)
├── data/                         # Datasets for training/testing
├── docs/                         # Reference & subsystem documentation
│   ├── api/                      # API schema and reference docs
│   ├── cascor/                   # CasCor backend integration docs
│   ├── cassandra/                # Cassandra integration docs
│   ├── ci_cd/                    # CI/CD pipeline documentation
│   ├── demo/                     # Demo mode behavior & usage
│   ├── deployment/               # Kubernetes deployment plan
│   ├── history/                  # Archived/superseded documentation
│   ├── redis/                    # Redis integration docs
│   ├── testing/                  # Testing guides and advanced scenarios
│   └── *.md                      # Quick start, environment setup, reference, etc.
├── images/                       # Generated images/screenshots
├── logs/                         # Log files (runtime)
├── notes/                        # Development notes and implementation details
│   ├── analysis/                 # Technical analyses
│   ├── development/              # Dev roadmaps and phase work
│   ├── fixes/                    # Bug fix plans and reports
│   ├── history/                  # Historical analyses and audits
│   ├── integration/              # Integration phase analysis (phases 0-5)
│   ├── mcp/                      # MCP server setup guides
│   ├── pull_requests/            # PR descriptions
│   ├── releases/                 # Release notes (v0.14.0+)
│   ├── research/                 # Research proposals
│   └── templates/                # Issue, PR, release note templates
├── reports/                      # Test coverage and CI reports
├── scripts/                      # Service management scripts
│   ├── generate_dep_docs.sh      # Dependency documentation generator
│   ├── juniper-canopy.service    # systemd user unit
│   ├── juniper-canopy@.service   # systemd system unit; logs to /var/log/juniper
│   └── juniper-ctl               # Service control utility
├── src/                          # Source code
│   ├── backend/                  # CasCor backend integration & adapters
│   │   ├── __init__.py           # Backend factory (create_backend)
│   │   ├── protocol.py           # BackendProtocol typing interface
│   │   ├── demo_backend.py       # DemoBackend (wraps DemoMode)
│   │   ├── service_backend.py    # ServiceBackend (wraps CascorServiceAdapter)
│   │   ├── cascor_service_adapter.py # juniper-cascor-client wrapper
│   │   ├── circuit_breaker.py    # Fault tolerance
│   │   ├── cassandra_client.py   # Optional Cassandra integration
│   │   ├── redis_client.py       # Optional Redis connection (health and statistics)
│   │   ├── data_adapter.py       # Data normalization
│   │   ├── training_monitor.py   # Metrics collection (TrainingState)
│   │   ├── training_state_machine.py # FSM for training control
│   │   ├── state_sync.py         # State synchronization
│   │   └── statistics.py         # Statistics module
│   ├── communication/            # WebSocket management & protocol
│   │   └── websocket_manager.py  # WebSocket connection and broadcast management
│   ├── frontend/                 # Dash dashboard components & callbacks
│   │   ├── dashboard_manager.py  # DashboardManager orchestrator
│   │   ├── base_component.py     # BaseComponent for UI modules
│   │   ├── callback_context.py   # Callback context utilities
│   │   ├── tooltips.py           # UI tooltips
│   │   └── components/           # Individual UI panel components
│   │       ├── about_panel.py
│   │       ├── candidate_metrics_panel.py
│   │       ├── cassandra_panel.py
│   │       ├── dataset_plotter.py
│   │       ├── decision_boundary.py
│   │       ├── hdf5_snapshots_panel.py
│   │       ├── metrics_panel.py
│   │       ├── network_visualizer.py
│   │       ├── parameters_panel.py
│   │       ├── redis_panel.py
│   │       ├── training_metrics.py
│   │       ├── tutorial_panel.py
│   │       └── worker_panel.py
│   ├── logger/                   # Logging system
│   │   └── logger.py             # Structured JSON/text logging
│   ├── tests/                    # Test suite
│   │   ├── unit/                 # Unit tests (fast, no external deps)
│   │   │   ├── backend/          # Backend component unit tests
│   │   │   └── frontend/         # Frontend component unit tests
│   │   ├── integration/          # Integration tests (DB, files, backend)
│   │   │   └── backend/          # Backend integration tests
│   │   ├── regression/           # Regression tests for fixed bugs
│   │   ├── performance/          # Performance/benchmark tests
│   │   ├── fixtures/             # Additional test fixtures
│   │   ├── mocks/                # Mock implementations
│   │   ├── data/                 # Test data generators
│   │   └── helpers/              # Test utility functions
│   ├── main.py                   # FastAPI + Dash application entrypoint
│   ├── settings.py               # Pydantic BaseSettings configuration (primary)
│   ├── config_manager.py         # Legacy YAML-based configuration (deprecated)
│   ├── canopy_constants.py       # Central constants (see "Constants Management")
│   ├── demo_mode.py              # Demo mode simulation
│   ├── discovery.py              # Auto-discovery of cascor instances
│   ├── health.py                 # Health check probes (/v1/health/*)
│   ├── middleware.py             # Security, rate limiting, CSP headers
│   ├── observability.py          # Sentry, Prometheus, request ID middleware
│   ├── security.py               # API key authentication, rate limiting
│   └── secrets_util.py           # Environment secret management
├── util/                         # Utility scripts (bash, invoked via ./demo, etc.)
│   └── verification/             # Verification helper scripts
├── .env.dev                      # Development environment variables
├── .env.example                  # Example environment template
├── .env.prod                     # Production environment variables
├── .mcp.json                     # MCP server configuration
├── AGENTS.md                     # This file
├── CHANGELOG.md                  # Chronological change history
├── CLAUDE.md -> AGENTS.md        # Symlink for Claude Code
├── Dockerfile                    # Root-level container image
├── LICENSE                       # MIT License
├── README.md                     # Project overview
├── conftest.py                   # Root pytest config (adds src/ to path)
├── demo                          # Symlink -> util/juniper_canopy-demo.bash
├── pyproject.toml                # Python project config (black, isort, pytest, coverage)
├── requirements.lock             # Locked dependencies
└── try                           # Symlink -> util/juniper_canopy.bash
```

### Key Components

1. **FastAPI Backend** (`src/main.py`)
   - RESTful API endpoints (30+ routes)
   - WebSocket endpoints for real-time communication (`/ws/training`, `/ws/control`, `/ws`)
   - Dash app integration via WSGI middleware (`a2wsgi`)
   - Async lifespan manager for startup/shutdown orchestration

2. **Pydantic Settings** (`src/settings.py`)
   - Primary configuration via `JUNIPER_CANOPY_*` env vars
   - Typed, validated settings with nested model hierarchy
   - Legacy `CASCOR_*` fallback with deprecation warnings
   - See [Configuration Management](../AGENTS.md#configuration-management) for details

3. **Dash Dashboard** (`src/frontend/dashboard_manager.py`)
   - `DashboardManager` orchestrates all UI components
   - 13 specialized panel components in `frontend/components/`
   - Interactive real-time plotting via Plotly/Dash callbacks
   - **Training counter semantics (Step / Epoch / Iteration / Hidden Units).** The
     header, Network Info panel and metrics tiles render cascor's training counters,
     whose meanings are the **C2b contract** (single source of truth: juniper-cascor
     [`docs/api/JUNIPER_CASCOR_API_REFERENCE.md`](https://github.com/pcalnon/juniper-cascor/blob/main/docs/api/JUNIPER_CASCOR_API_REFERENCE.md)
     — "Counter semantics (C2b)"; reconciled in cascor#400). Do not conflate them:
     `current_epoch`/`current_step` = completed **training steps** (one initial output
     pass + one per growth iteration), rendered "Step" — **not** an inner epoch;
     `grow_iteration`/`grow_max` = the true growth **"Iteration"** (vs `max_iterations`),
     distinct from the hidden-unit count; `hidden_units`/`max_hidden_units` = installed
     units vs capacity; `output_epoch`/`candidate_epoch` (+ `*_total_epochs`) = the
     phase-qualified within-pass **"Epoch"** (resets to 0 at each phase entry by design);
     `max_epochs` = the **derived display budget** (`output_epochs + min(max_iterations,
     max_hidden_units) * (candidate_epochs + output_epochs)`), surfaced as the Parameters
     panel's "Maximum Total Epochs" — **not** an `Epoch: X / Y` fraction against the step
     counter (different units). `DashboardManager._counter_displays()` is the shared
     mapping helper; regressions live in `src/tests/unit/frontend/test_n6_counter_semantics.py`.

4. **Backend Protocol & Factory** (`src/backend/protocol.py`, `src/backend/__init__.py`)
   - `BackendProtocol` defines the typing interface for all backends
   - Factory function `create_backend()` selects DemoBackend or ServiceBackend based on settings
   - Dependency injection pattern for testability

5. **Service Backend** (`src/backend/service_backend.py`, `src/backend/cascor_service_adapter.py`)
   - `ServiceBackend` wraps `CascorServiceAdapter` for production use
   - `CascorServiceAdapter` uses `juniper-cascor-client` for REST/WebSocket communication
   - Circuit breaker pattern for fault tolerance (`src/backend/circuit_breaker.py`)
   - State synchronization with remote cascor (`src/backend/state_sync.py`)

6. **Demo Backend** (`src/backend/demo_backend.py`, `src/demo_mode.py`)
   - `DemoBackend` wraps `DemoMode` for offline development
   - Simulated CasCor training loop with realistic metrics
   - Thread-safe operation via locks and events

7. **Training State Machine** (`src/backend/training_state_machine.py`, `src/backend/training_monitor.py`)
   - FSM for training command validation (START, STOP, PAUSE, RESUME, RESET)
   - `TrainingPhase` enum: IDLE, OUTPUT, CANDIDATE, INFERENCE
   - `TrainingStatus` enum: STOPPED, STARTED, PAUSED, COMPLETED, FAILED
   - Thread-safe global state tracking via `TrainingState`

8. **WebSocket Manager** (`src/communication/websocket_manager.py`)
   - Connection management with heartbeat
   - Thread-safe broadcasting via `broadcast_from_thread()`
   - Message builder functions for standardized schemas

9. **Health & Observability** (`src/health.py`, `src/observability.py`)
   - Health check probes: `/v1/health`, `/v1/health/live`, `/v1/health/ready`
   - Dependency probing (JuniperData, CasCor availability)
   - Sentry integration, Prometheus metrics, request ID middleware

10. **Infrastructure Clients** (`src/backend/redis_client.py`, `src/backend/cassandra_client.py`)
    - Optional Redis server: health and statistics for the Redis tab. Reads `REDIS_URL`, `REDIS_PASSWORD_FILE` and `REDIS_CA_FILE` (`docs/redis/REDIS_INTEGRATION_REFERENCE.md`)
    - Optional Cassandra time-series storage (soft-fail if not installed)
    - Status endpoints for monitoring

11. **Security & Middleware** (`src/security.py`, `src/middleware.py`)
    - API key authentication
    - Rate limiting
    - CSP headers, CORS configuration

12. **Constants Module** (`src/canopy_constants.py`)
    - Centralized application constants
    - Type-safe configuration values
    - Training parameters, UI settings, server config

---

## Hierarchy Depth Filter (CAN-020)

Operator surface: the Network Topology tab's **Hidden depth** slider
(`network-visualizer-depth-slider`). Developer contract below. User-facing
copy lives in [`USER_MANUAL.md` § Network Topology Tab](USER_MANUAL.md#network-topology-tab).

### Intent

CasCor cascade order *is* the hierarchy: `hidden_0` was added first,
`hidden_N-1` most recently. The slider keeps the first `K` hidden units
(and any edge that touches a dropped unit) so a deep cascade can be read
one prefix at a time. It is a **view filter** — it does not change the
backend network.

The control is hidden until `topology.hidden_units >= 1`. Slider `max`
tracks the live hidden-unit count clientside; a user-picked `K` persists
across `cascade_add` as long as it is still in range, otherwise it snaps
to the new max (show all).

### Filter contract

`NetworkVisualizer._apply_hierarchy_filter(topology, depth, n_hidden_total)`
is the oracle. It never mutates the input dict (that payload is a Dash
store other callbacks also read). No-op arms return the original
reference and label `"all"`:

| `depth` / `n_hidden_total` | Graph | Label |
| --- | --- | --- |
| `depth is None` | unchanged | `"all"` |
| `depth <= 0` | unchanged | `"all"` |
| `depth >= n_hidden_total` | unchanged | `"all"` |
| `n_hidden_total == 0` | unchanged | `"all"` |
| `0 < depth < n_hidden_total` | `hidden_units` capped at `depth`; drop any edge whose `from`/`to` is `hidden_K` with `K >= depth` | `"{depth} of {n_hidden_total}"` |

Unparseable node ids (`hidden_x`) are kept — the filter cannot decide.

**`0` means "no filter", not "show zero units."** The slider ships
`min=0, max=0, value=0`. Treating rest-state `0` as a real depth would
blank the graph. The same rest state is why a label that only special-
cases `v === nHidden` reads `"0 of 40"` while all 40 units are drawn.

The filter runs inside `update_network_graph` **before** `compute_hash`,
so a depth change invalidates the figure cache. That callback is the
starvation-prone rebuild (measured **1.5–31 s**; F-CANOPY-037 / -039 /
-043). Do not add `-depth-label.children` as a ninth Output of it —
the number under the thumb would lag the drag by seconds, and two of
the four return paths are empty-figure exits with no meaningful label.

### Label wiring (F-CANOPY-042)

Two defects, one finding id.

**Defect A — State vs Input.** The label *was* the fourth Output of the
clientside slider-bounds sync. That callback's only Input is
`-topology-store.data`; `-depth-slider.value` rode as **State**. A
State is read when something *else* fires, so moving the slider
recomputed nothing. Since canopy#542 identity-suppressed the topology
store, at idle the label never updated at all.

The obvious repair is structurally unavailable: adding
`Input(-depth-slider, "value")` to that callback makes one
component-property both an Input and an Output of a single callback,
which Dash rejects at registration as a circular dependency. The
bounds-sync callback **must** keep writing `max` and `value` (it bumps
`max` on grow and snaps an out-of-range pick). Therefore the label
cannot live there.

**Defect B — two meanings of `0`.** The filter's `depth <= 0` arm is
`"all"`. The old clientside rule was `(v === nHidden) ? "all" : v + " of " + nHidden`.
On a loaded 40-unit network the control *read* `"0 of 40"` while all 40
units were displayed, before anyone touched anything. Fixing the wiring
alone would not have fixed this.

**The repair (canopy#570, on `main`):** a second clientside
callback owns `-depth-label.children` with Inputs
`[-depth-slider.value, -topology-store.data]` — both operands of the
filter, because a grow event changes the denominator with no user
action. The JavaScript guard is a condition-for-condition
transliteration of `_apply_hierarchy_filter`. The bounds-sync callback
returns three elements (`max`, `value`, container `style`). #570 merged,
so Defect A and Defect B are fixed on `main`.

### Dual definition — change one, change both

`_apply_hierarchy_filter` still *returns* the label. The rebuild
discards it on purpose so the readout is not stuck behind the 1.5–31 s
paint. That return value stays the definition the clientside rule
transliterates. A label that says `"0 of 40"` while the filter returns
the unfiltered topology is exactly F-CANOPY-042. Edit the Python guard
and the JavaScript guard in the same change.

### Tests

On `main`:

```bash
cd src
pytest tests/unit/test_network_visualizer.py -k "Hierarchy or hierarchy or depth" -v
```

`TestHierarchyDepthFilter` drives the Python oracle directly (None / 0 /
at-total / above-total / keep-3 / drop-edges / no-mutate /
malformed-id). `TestHierarchyDepthSliderWiring` is source-level only —
it does not execute the clientside function.

The #570 suite (`src/tests/unit/frontend/test_f042_depth_filter_label.py`)
asserts wiring against `app._callback_list` after a
real `register_callbacks`, executes the registered JavaScript under
`node` over a 48-case grid with `_apply_hierarchy_filter` as the oracle,
and pins that no callback has `-depth-slider.value` as both Input and
Output. Do not replace that shape with a test that re-types the
production expression and asserts against its own copy — that class let
F-CANOPY-041b and F-CANOPY-045 ship green.

E2E rows M-TOPOLOGY-06 / M-TOPOLOGY-07 live in juniper-ml. The old
M-TOPOLOGY-06 predicate was `label == want OR counts["hidden"] == want`
and passed on the counts branch while the label stayed `"0 of 40"`.
M-TOPOLOGY-07 recorded the label but scored `display` alone.

### Pitfalls

- Do not merge the label back into the bounds-sync callback. Dash will
  refuse the registration (or a future "simplification" will silently
  restore Defect A).
- Do not route the label through `update_network_graph`. Correct by
  construction, unusable under the thumb.
- Do not treat slider `value=0` as "show zero hidden units."
- Do not mutate the topology dict inside the filter.
- Count writers by grepping the store / component id, not by reading
  the handler you happened to open (`allow_duplicate` and a split
  clientside callback are both easy to miss). Same lesson as the
  `metrics-panel-metrics-store` hazard in `AGENTS.md`.

---

## Topology Node Selection (F-CANOPY-046)

Operator surface: the Network Topology tab's selection panel
(`network-visualizer-selection-info`) and the `-selected-nodes` store.
Developer contract below. User-facing copy lives in
[`USER_MANUAL.md` § Network Topology Tab](USER_MANUAL.md#network-topology-tab).

Click or box/lasso a node to inspect it. The store is view state — it
does not change the backend network. `update_network_graph` takes
`-selected-nodes.data` as a real **Input** and draws a highlight overlay
(`_create_selection_highlight`). Any write to that store, identical or
not, rebuilds the figure (measured **1.5–31 s**; F-CANOPY-037 / -039 /
-043). canopy#542 identity-suppressed the *topology* store; this store
has no such guard.

### How a click becomes a node (F-CANOPY-044 / F-CANOPY-045)

`handle_node_selection` (`prevent_initial_call=True`) has two Inputs on
`main`: `-graph.clickData` and `-graph.selectedData`.

**F-CANOPY-044.** Edges are drawn *to* node centres, so a click aimed at
a node resolves to an EDGE trace (measured 0 of 7 clicks landing on a
node trace). Edge points have no `text`. The handler reads
`point.get("text") or point.get("customdata")`. The edge traces carry
the endpoint node labels in `customdata`, so a click on an edge vertex
still identifies the node there. Reordering traces so the node series
come first does **not** break plotly's pick — do not "fix" this by
shuffling `data` order.

**F-CANOPY-045.** Layer is the first word of that same label
(`Input` / `Hidden` / `Output`), not `curveNumber`. The old
`layer_names[min(curve_number, 4)]` table is correct only if the node
traces are curves 2–4. With one trace per connection they sit at
~1888–1890, so every node reported `"Output"`.

`node_id` is `text.lower().replace(" ", "_")` (`"Hidden 0"` →
`hidden_0`).

### What actually clears a selection

| Gesture | Result on `main` |
| --- | --- |
| Click the already-selected node again | Clears. The toggle branch returns `[]`. |
| Click any member of a box/lasso set | Clears the **whole** set (same toggle: `node_id in current_selection` → `[]`). |
| Click empty canvas | **Nothing.** Plotly emits `plotly_click` only on a point hit. `clickData` does not change, the callback never runs. Measured: 7 empty-canvas clicks, 0 events. |
| Box / lasso (`select2d` / `lasso2d`) | Selects. Panel lists up to 5 ids. Box points use `text` only (no `customdata` fallback). |

The panel *used to say* *"(Click again or elsewhere to deselect)"* after a
click and *"(Click elsewhere to deselect)"* after a box select. The
"again" half is true. The "elsewhere" half was never implemented — only
described, which is why canopy#573 removed it. On `main` the click hint
reads *"(Click again to deselect)"* and the box branch carries **no**
hint at all.

### Store write cost

The fall-through at the bottom of `handle_node_selection` *used to write*
`[]` unconditionally. Because `-selected-nodes` is an Input of
`update_network_graph`, a click that resolved to nothing (or a clear of
an already-empty store) paid the full 1.5–31 s rebuild. canopy#573 added
the `if not current_selection: return dash.no_update` guard. Assert
`is dash.no_update`, **not** `== []` — equality passes against the broken
write, so an `== []` test cannot tell the repair from the defect.

### The repair (canopy#573, on `main`)

A **"Clear selection"** button (`-clear-selection`) is wired as a third
**Input** (the click *is* the trigger) and a fourth Output that sets
`display` to `inline-block` only while something is selected — no dead
button on an empty panel. The click hint keeps *"(Click again to
deselect)"* and drops *"or elsewhere"*. The box branch drops its hint
entirely; the visible button carries the affordance.

Both clear paths return `dash.no_update` on all four Outputs when
`current_selection` is already empty.

A clientside listener on the graph container would literally satisfy
the old sentence and was rejected: it races plotly's own event path,
and this is the callback family this arc has repeatedly starved.

### Tests

On `main`:

```bash
cd src
pytest tests/unit/frontend/test_f044_node_click_selection.py -v
```

Every test in that file reaches the real registered callback or the
real trace builder. Do not replace it with a test that re-types
`layer_names[min(curve_number, 4)]` and asserts against its own copy —
that class let F-CANOPY-045 ship green while every node read
`"Output"`.

`test_network_visualizer_callbacks.py` `TestHandleNodeSelectionCallback`
still drives a *re-implementation* (`_simulate_handle_node_selection`)
for several cases; treat those as historical, not as the contract.

The #573 suite (`src/tests/unit/frontend/test_f046_clear_selection.py`)
reaches the real callback, builds its argument list
from the live signature, and asserts `is dash.no_update` on the empty-
clear path. Adding an Input and an Output changes arity: three existing
files invoke the callback for real
(`test_f044_node_click_selection.py`,
`test_network_visualizer_callbacks.py`,
`tests/regression/test_dark_mode_info_panels.py`). The last two locate
it by Output key, not by the function name — a grep for
`handle_node_selection` misses them.

E2E row M-TOPOLOGY-12 lives in juniper-ml. On a build with no clear
control it scores **BLOCKED**, not FAIL. The empty-canvas click is
still recorded (and still produces zero `plotly_click` events) as the
evidence for why the contract changed.

- Do not add a container-level click listener to "make elsewhere work."
  It races plotly and starves this callback family (F-CANOPY-037 / -039
  / -043).
- Do not write `[]` over an already-empty `-selected-nodes`. Return
  `dash.no_update`.
- Do not derive layer from `curveNumber`. The label is the contract.
- Do not require `point.text` without the `customdata` fallback. Most
  node-aimed clicks land on an edge.
- When changing this callback's arity, grep the **Output key**
  (`-selected-nodes.data`), not the handler name.
- Count writers by grepping the store id. `-selected-nodes` has one
  writer today; an `allow_duplicate` second writer would be invisible
  from the handler you happened to open.

## Plotly PNG Export (F-CANOPY-047)

Operator surface: the Network Topology modebar camera
(`dcc.Graph` `toImageButtonOptions` in
[`network_visualizer.py`](../src/frontend/components/network_visualizer.py)).
The policy that lets that button produce a file is
`SecurityConstants.DEFAULT_CSP_POLICY`, served on every response by
[`SecurityHeadersMiddleware`](../src/middleware.py).

User-facing copy lives in

The camera rasterises the figure as **SVG → Blob → `<img>` → canvas →
`toDataURL`**. That `<img>` load is a `blob:` URL. Without `blob:` in
`img-src`, the browser refuses it, plotly's promise rejects with a bare
`[object Event]`, no `<a download>` is clicked, and the operator sees
a correctly configured button that does nothing. The console is the
only signal:

```text
Loading the image 'blob:http://127.0.0.1:8051/...' violates the
following Content Security Policy directive: "img-src 'self' data:".
```

SVG export from the same menu still works — serialisation never hits
`img-src`. The defect is the scheme, not the figure.

### Current policy (on `main`, canopy#565)

`SecurityConstants.DEFAULT_CSP_POLICY` is:

```text
default-src 'self';
style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net;
script-src 'self' 'unsafe-inline';
img-src 'self' data: blob:;
frame-ancestors 'none'
```

`main.py` mounts `SecurityHeadersMiddleware()` with no override.
`middleware._DEFAULT_CSP` is an alias of that constant — pin both, or a
test that only reads the constant cannot fail for what the browser
gets.

There is **no** `JUNIPER_CANOPY_*` setting for CSP. Editing
`DEFAULT_CSP_POLICY` is the production path.

### Two `img-src` schemes, two consumers

| Scheme | Consumer | What breaks without it |
| --- | --- | --- |
| `data:` | Bootstrap form-control SVG icons | Sidebar / form controls fail to render |
| `blob:` | Plotly PNG rasteriser (F-CANOPY-047) | Modebar camera silently produces no file |

These are **not** interchangeable. Replacing `data:` with `blob:`
fixes plotly and breaks every Bootstrap form control. Adding `blob:`
without keeping `data:` is the same class. The two regression files
exist so a future edit that satisfies one while breaking the other
fails a test named after the thing it broke:

- [`test_csp_bootstrap_cdn.py`](../src/tests/regression/test_csp_bootstrap_cdn.py)
  pins `data:` (and the Bootstrap CDN on `style-src`).
- [`test_csp_plotly_image_export.py`](../src/tests/regression/test_csp_plotly_image_export.py)
  pins `blob:`. `test_middleware_coverage.py` still only asserts
  `data:` — that is why the dedicated file exists.

### Scope: `blob:` is img-only

`blob:` URLs are minted by this page's own scripts and are opaque
origins a third party cannot forge. Allowing them for **IMG** does not
admit external content. That case does **not** extend to executing
`blob:` script.

Do not add `blob:` to `script-src` or `default-src`. Do not open
`img-src` with `*` or `http:`. The plotly file asserts all four.

### UI contract

`network_visualizer.py` sets `toImageButtonOptions` to
`format: png`, `scale: 2`. The rebuild path (`_dynamic_graph_config`)
also stamps `filename: canopy_network_<YYYYmmdd>_<HHMMSS>`. The
layout-time graph omits the filename (plotly's default applies until
the first rebuild). The button is present and correctly configured
even when CSP blocks the rasteriser — that is why the failure is
silent.

Measured live (juniper-ml
`util/ad-hoc/2026-09-03_modebar_download_probe.py`) against the
pre-fix policy: topology PNG scale=2 failed in 4.4 s with
`[object Event]`; scale=1 failed the same way; SVG export wrote
1,211,031 bytes; a 10×10 SVG failed via `blob:` and succeeded via
`data:` on the same page.

A control that itself rasterises through a `blob:` URL proves
nothing: it fails for the same reason as the subject.

pytest tests/regression/test_csp_plotly_image_export.py \
       tests/regression/test_csp_bootstrap_cdn.py -v

- Do not replace `data:` with `blob:`. Add, do not swap.
- Do not put `blob:` on `script-src` or `default-src`.
- Do not "fix" a silent camera by widening `img-src` to `*`.
- Do not treat a green `test_middleware_coverage.py` as evidence
  plotly export works — that file does not pin `blob:`.
- Do not introduce a CSP env override without teaching both tests
  to read the value that actually ships on the response.

## Sidebar model summary (X11)

The sidebar line under **Model:** is `nn-model-summary`. It is the only at-rest indicator of which model is selected:
the dropdown that used to show the current value is gone, and **▸ change** (`nn-model-change-button`) opens the selection modal.
Landed in canopy#680. The unknown wording is the Overtoad's ruling of 2026-09-24; the **NOT ACTIVE** sentence dates from canopy#592 (X1).

`DashboardManager._model_summary_text` renders the answer of `model_registry.selection_is_live(nn_model, backend)`.
A recurrence-provider model (`juniper-recurrence`) is live only when `backend` is `recurrence`. Every other known model, including CasCor (`in-process`), is live when `backend` is `service` or `demo`; there is no `cascor` backend type. A key the registry does not know is treated as not needing recurrence. `swapped` is not the test: re-selecting the model that is already running also leaves `swapped` false.

The same predicate (canopy#601, N5) gates Start and **Apply Dataset** (`_update_button_appearance_handler`) and the server's start refusals (`main._selection_inactive_reason`), so the label, the control, and the run cannot answer differently. canopy#592 fixed the label alone and left the run misattributed.

| Answer | When | Sidebar text |
| --- | --- | --- |
| `True` | The payload's `backend` serves the selection | `Active: <label>`, then `· version <v>` when the payload carries `version` (W1.7) |
| `False` | The payload names a backend that does not serve the selection | `Selected: <label> · NOT ACTIVE — the <backend> backend is running` |
| `None` | No model key, or no `backend` | `Selected: <label> · backend status unknown` |

`UNKNOWN_LIVENESS_NOTE` is the literal `backend status unknown`. When `status` is not `live`, a lifecycle note is inserted first (`coming_soon` renders `· coming soon`), so Recurrence at `coming_soon` with no `backend` would read `Selected: Recurrence (LMU) · coming soon · backend status unknown`. Both shipped models are `live`, so the first-paint seed has no lifecycle clause:

`Selected: CasCor (Cascade-Correlation) · backend status unknown`

Unknown is not disagreement. It names no backend, it does not disable Start, and `_train_gate_notice_handler` stays hidden. `False` does both: Start and **Apply Dataset** disable, and the warning repeats `INACTIVE_SELECTION_REMEDY`, the same sentence the server's 409 carries. Other gates still disable Start on their own (no dataset selected, a model that is not trainable).

Clearing the model is a different sentence, written by the clear path: `No model selected — all datasets shown; choose one to train` (`CLEARED_MODEL_SUMMARY`).

### When the unknown sentence is written

The layout seeds `nn-model-summary` from `_initial_model_summary()`, which calls the helper with the default model (`cascor`) and no `backend`. Nothing has asked the backend. That seed used to read `Active: CasCor`.

`params-init-interval` fires once, about a second after mount, and runs `_hydrate_selection_handler`, which `GET`s `/api/selection`. A 200 that includes `nn_model` replaces the summary with the helper applied to that body. The body carries `backend` (`service`, `demo`, or `recurrence`), so a healthy mount leaves **Active** or **NOT ACTIVE**. A model selection writes the summary the same way, from the `POST /api/model/select` response (`_select_model_handler`), which also carries `backend`.

The unknown sentence is written again when that read fails: a transport error, a non-OK status, or a 200 whose `nn_model` is missing. The handler logs `Selection hydration read failed (...); keeping the seeded selection`, returns `DEFAULT_MODEL_KEY`, the unknown summary, and a payload of only `{"dataset": {"value": None, "source": "unknown", "generator": None}}`. Leaving the summary at `no_update` was the defect: the seed's **Active** claim survived the read that had just failed.

`GET /api/selection` still returns model fields when `backend.get_status` fails. That path degrades `dataset` and keeps `backend`, so a 200 the dashboard receives does not show this sentence.

### What not to do

- Do not render `None` as **Active**. **Active** requires a round-tripped `backend` that serves the model.
- Do not render `None` as **NOT ACTIVE**. That sentence names a backend, and it disables Start.
- Do not gate the summary on `swapped`.
- Do not leave the summary at `no_update` when the mount read fails. It has to follow the key store's fallback.
- Do not give the summary, the Start gate, or `main._selection_inactive_reason` a predicate of its own. All three call `selection_is_live`.

### Tests

`TestX11UnknownLivenessIsNotActive` in `src/tests/regression/test_selection_reachability_guardrails.py`. Its `test_the_first_paint_seed_is_the_unknown_state` reads the seed off the shipped layout, not only off the helper. `test_initial_model_summary_seeds_the_default_model` in `src/tests/regression/test_model_table.py` also pins the helper's seed text.

```bash
cd src
pytest tests/regression/test_selection_reachability_guardrails.py -k X11 -v
```

## Constants Reference

Relocated verbatim from `AGENTS.md` § Constants Management (2026-10-26, to keep the always-loaded file under its memory budget when the temp-file rule landed) so it is read on demand rather than loaded into every session. The one edit is the Constants Guide link, re-rooted at `docs/`.

All application constants are centralized in `src/canopy_constants.py` for maintainability and type safety.

**Import and use constants:**

```python
from canopy_constants import TrainingConstants, DashboardConstants

# Use in your code
max_epochs = TrainingConstants.MAX_TRAINING_EPOCHS
interval = DashboardConstants.FAST_UPDATE_INTERVAL_MS
```

**Available constant classes:**

- `TrainingConstants` - Training parameters (epochs, learning rates, hidden units)
- `DashboardConstants` - UI behavior (update intervals, timeouts, data limits)
- `ServerConstants` - Server configuration (host, port, WebSocket paths, discovery host/ports/timeout, health probe paths)
- `SecurityConstants` - HTTP security headers (CSP, HSTS, X-Frame-Options, etc.), default CSP policy, rate-limit headers, body-limit error messages, exempt paths
- `BackendConstants` - REST endpoint paths, backend adapter timeouts, retry tuning, status keys
- `WebSocketConstants` - WebSocket message types, ping/pong intervals, reconnect backoff
- `JuniperDataConstants` - JuniperData service URL defaults and dataset endpoint paths

**When to use constants:**

✅ Values used in multiple places  
✅ Configuration defaults and limits  
✅ Values that improve code clarity  
❌ Test-specific values (keep in test files)  
❌ Calculated or runtime values  

**Adding new constants:**

See the comprehensive [Constants Guide](cascor/CONSTANTS_GUIDE.md) for detailed instructions on:

- How to add new constants
- Naming conventions (include units: `_MS`, `_S`, `_PX`)
- Constants vs configuration
- Best practices and examples

## Configuration Reference

Relocated verbatim from `AGENTS.md` (P3 of the shared-session-memory plan) so it is read on demand rather than loaded into every session.

### Configuration Hierarchy

The juniper_canopy application uses a three-level configuration hierarchy (highest to lowest priority):

1. **Pydantic BaseSettings** (`src/settings.py`) - `JUNIPER_CANOPY_*` environment variables with typed validation
2. **YAML Configuration** (`conf/app_config.yaml`) - Deployment-specific settings (legacy)
3. **Constants Module** (`src/canopy_constants.py`) - Application defaults

> **Note**: The previous `CASCOR_*` environment variable prefix is deprecated but still supported with deprecation warnings. All new code should use `JUNIPER_CANOPY_*`.

### Pydantic Settings (Primary)

The `Settings` class in `src/settings.py` provides typed, validated configuration:

```python
from settings import get_settings

settings = get_settings()
host = settings.server.host       # "127.0.0.1"
port = settings.server.port       # 8050
demo = settings.demo_mode         # False
```

### Environment Variable Overrides

All configuration values can be overridden via environment variables with the `JUNIPER_CANOPY_` prefix. Nested settings use double-underscore (`__`) as delimiter.

#### Server Configuration

```bash
export JUNIPER_CANOPY_SERVER__HOST=0.0.0.0      # Server bind address (default: 127.0.0.1)
export JUNIPER_CANOPY_SERVER__PORT=8051          # Server port (default: 8050)
export JUNIPER_CANOPY_SERVER__DEBUG=true         # Debug mode (default: false)
```

#### Training Parameters

```bash
export JUNIPER_CANOPY_TRAINING__EPOCHS__DEFAULT=300          # Default epochs (default: 1000000)
export JUNIPER_CANOPY_TRAINING__LEARNING_RATE__DEFAULT=0.02  # Learning rate (default: 0.01)
export JUNIPER_CANOPY_TRAINING__HIDDEN_UNITS__DEFAULT=500    # Max hidden units (default: 1000)
```

#### Backend Integration

```bash
export JUNIPER_CANOPY_BACKEND_PATH=/path/to/cascor  # CasCor backend path (default: ../juniper-cascor)
export JUNIPER_CANOPY_CASCOR_SERVICE_URL=http://localhost:8200  # CasCor service URL
export JUNIPER_CANOPY_JUNIPER_DATA_URL=http://localhost:8100    # JuniperData service URL
```

#### CasCor Auto-Discovery

```bash
export JUNIPER_CANOPY_CASCOR_DISCOVERY__ENABLED=true          # Enable auto-discovery (default: true)
export JUNIPER_CANOPY_CASCOR_DISCOVERY__HOST=localhost         # Discovery host (default: localhost)
export JUNIPER_CANOPY_CASCOR_DISCOVERY__PORTS=[8200]           # Ports to probe (default: [8200])
export JUNIPER_CANOPY_CASCOR_DISCOVERY__TIMEOUT_SECONDS=2.0   # Probe timeout (default: 2.0)
```

#### WebSocket Configuration

```bash
export JUNIPER_CANOPY_WEBSOCKET__MAX_CONNECTIONS=100      # Max concurrent connections (default: 50)
export JUNIPER_CANOPY_WEBSOCKET__HEARTBEAT_INTERVAL=60    # Heartbeat interval in seconds (default: 30)
export JUNIPER_CANOPY_WEBSOCKET__RECONNECT_ATTEMPTS=10    # Reconnection attempts (default: 5)
export JUNIPER_CANOPY_WEBSOCKET__RECONNECT_DELAY=5        # Delay between reconnects (default: 2)
```

#### Demo Mode

```bash
export JUNIPER_CANOPY_DEMO_MODE=true             # Enable demo mode (default: false)
export JUNIPER_CANOPY_DEMO_UPDATE_INTERVAL=0.5   # Simulation step interval (default: 1.0)
export JUNIPER_CANOPY_DEMO_CASCADE_EVERY=40      # Add hidden unit every N epochs (default: 30)
```

#### Logging & Observability

```bash
export JUNIPER_CANOPY_LOG_LEVEL=DEBUG             # Log level (default: INFO)
export JUNIPER_CANOPY_LOG_FORMAT=json             # Log format: text or json (default: text)
export JUNIPER_CANOPY_SENTRY_DSN=https://...      # Sentry DSN for error tracking (default: unset)
export JUNIPER_CANOPY_METRICS_ENABLED=true        # Enable Prometheus metrics (default: false)
```

#### Rate Limiting & CORS

```bash
export JUNIPER_CANOPY_RATE_LIMIT_ENABLED=true                  # Enable rate limiting (default: false)
export JUNIPER_CANOPY_RATE_LIMIT_REQUESTS_PER_MINUTE=120       # Requests per minute (default: 60)
export JUNIPER_CANOPY_CORS_ORIGINS='["http://localhost:3000"]'  # Allowed CORS origins (default: [])
```

#### Shared / Cross-Service Variables

```bash
export JUNIPER_DATA_URL=http://localhost:8100       # JuniperData URL (shared, no prefix)
export JUNIPER_DATA_API_KEY=your-api-key            # JuniperData API key
export JUNIPER_CASCOR_API_KEY=your-api-key          # CasCor API key
export CANOPY_API_KEY=your-api-key                  # Canopy API key (disables /docs if set)
```

### Legacy CASCOR_* Environment Variables

The following legacy variables are supported with deprecation warnings:

| Legacy Variable | New Variable | Notes |
|----------------|-------------|-------|
| `CASCOR_DEMO_MODE` | `JUNIPER_CANOPY_DEMO_MODE` | Boolean flag |
| `CASCOR_BACKEND_PATH` | `JUNIPER_CANOPY_BACKEND_PATH` | Path to cascor |
| `CASCOR_SERVICE_URL` | `JUNIPER_CANOPY_CASCOR_SERVICE_URL` | Service URL |

If both legacy and new variables are set, the new `JUNIPER_CANOPY_*` variable takes precedence.

### YAML Configuration (Secondary)

Configuration file location: `conf/app_config.yaml`

The YAML configuration is a secondary layer used by the legacy `ConfigManager`. New settings should be added to `settings.py` instead.

### Using Configuration in Code

```python
from settings import get_settings
from canopy_constants import ServerConstants

# Primary: use Pydantic Settings
settings = get_settings()
host = settings.server.host       # Typed, validated
port = settings.server.port

# Constants: for values not in Settings
default_host = ServerConstants.DEFAULT_HOST
```

### Configuration Best Practices

1. **Use Pydantic Settings**: Add new config to `settings.py`, not `config_manager.py`
2. **Validate via type system**: Pydantic handles validation automatically
3. **Use the `JUNIPER_CANOPY_` prefix**: All new env vars must use this prefix
4. **Double-underscore for nesting**: `JUNIPER_CANOPY_SERVER__PORT=8051`
5. **Document all overrides**: Comment why environment variables are being set

### Testing Configuration

```bash
# Run configuration tests
cd src
pytest tests/unit/test_config_refactoring.py -v          # Unit tests
pytest tests/integration/test_config_integration.py -v   # Integration tests

# Test with environment variable overrides
export JUNIPER_CANOPY_TRAINING__EPOCHS__DEFAULT=500
export JUNIPER_CANOPY_SERVER__PORT=8051
./demo
# Verify dashboard shows updated settings

# Validate Settings loading
python -c "from settings import get_settings; s = get_settings(); print(f'port={s.server.port}')"
```

### Configuration Troubleshooting

**Problem**: Environment variable not taking effect

**Solution**: Check variable name and nesting delimiter

```bash
# Correct (new prefix with double-underscore nesting)
export JUNIPER_CANOPY_SERVER__PORT=8051

# Incorrect (single underscore — not nested)
export JUNIPER_CANOPY_SERVER_PORT=8051

# Legacy (still works but deprecated)
export CASCOR_SERVER_PORT=8051
```

**Problem**: Configuration value seems wrong

**Solution**: Check which settings layer is being used

```bash
# Inspect resolved settings
python -c "from settings import get_settings; s = get_settings(); print(s.model_dump())"
```

**Problem**: YAML configuration not loading

**Solution**: Verify YAML syntax and file location

```bash
# Validate YAML syntax
python -c "import yaml; yaml.safe_load(open('conf/app_config.yaml'))"
```

---

## Test Environment Variables Reference

Relocated verbatim from `AGENTS.md` § Quick Start Commands → Coverage → Test Environment Variables (2026-10-26, to keep the always-loaded file under its memory budget when the Overtoad's `tmp/` rulings landed) so it is read on demand rather than loaded into every session.

The test suite auto-skips certain tests unless you opt in via environment variables:

| Variable                   | Effect                                                          | Default |
| -------------------------- | --------------------------------------------------------------- | ------- |
| `CASCOR_BACKEND_AVAILABLE` | Enable tests marked `requires_cascor`                           | unset   |
| `RUN_SERVER_TESTS`         | Enable tests marked `requires_server`                           | unset   |
| `RUN_DISPLAY_TESTS`        | Enable tests marked `requires_display` in headless environments | unset   |
| `ENABLE_SLOW_TESTS`        | Run tests marked `slow`                                         | unset   |
| `CASSANDRA_INTEGRATION_TEST` | Enable Cassandra integration tests                            | unset   |
| `REDIS_INTEGRATION_TEST`  | Enable Redis integration tests (`util/redis_integration_test.bash` sets it and starts the servers) | unset   |
| `JUNIPER_DATA_E2E_TEST`   | Enable JuniperData end-to-end tests                             | unset   |

> **Note:** `conftest.py` **forces** `JUNIPER_CANOPY_DEMO_MODE=1` for the test process by default so tests do **not** require a real backend unless you explicitly enable it via `CASCOR_BACKEND_AVAILABLE=1`.

Example:

```bash
# Enable CasCor backend and slow tests
export CASCOR_BACKEND_AVAILABLE=1
export ENABLE_SLOW_TESTS=1
cd src
pytest -m "not requires_display" -v
```

## API and WebSocket Contract Reference

Relocated verbatim from `AGENTS.md` (P3 of the shared-session-memory plan) so it is read on demand rather than loaded into every session.

### REST API Endpoints

All REST endpoints defined in [src/main.py](../src/main.py) and [src/health.py](../src/health.py). Document request/response schemas in code docstrings.

#### Health & Status

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/` | Root redirect |
| `GET` | `/health` | Legacy health check |
| `GET` | `/api/health` | Legacy health check |
| `GET` | `/v1/health` | Standard health check |
| `GET` | `/v1/health/live` | Liveness probe |
| `GET` | `/v1/health/ready` | Readiness probe (checks JuniperData, CasCor) |

#### Training Control

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/api/train/start` | Start training |
| `POST` | `/api/train/pause` | Pause training |
| `POST` | `/api/train/resume` | Resume training |
| `POST` | `/api/train/stop` | Stop training |
| `POST` | `/api/train/reset` | Reset training state |
| `GET` | `/api/train/status` | Get training status |
| `POST` | `/api/set_params` | Apply training parameters |

#### Metrics & State

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/state` | Current training state |
| `GET` | `/api/status` | Training status |
| `GET` | `/api/metrics` | Current training metrics |
| `GET` | `/api/metrics/history` | Historical metrics |
| `GET` | `/api/network/stats` | Network statistics |

#### Network & Topology

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/topology` | Network topology |
| `GET` | `/api/topology/raw` | Raw topology data |
| `GET` | `/api/dataset` | Dataset information |
| `POST` | `/api/dataset/generate` | Generate dataset |
| `GET` | `/api/decision_boundary` | Decision boundary visualization |
| `GET` | `/api/statistics` | Network statistics |

#### Snapshots (HDF5)

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/v1/snapshots` | List snapshots |
| `GET` | `/api/v1/snapshots/history` | Snapshot history |
| `GET` | `/api/v1/snapshots/{id}` | Get specific snapshot |
| `POST` | `/api/v1/snapshots` | Create snapshot |
| `POST` | `/api/v1/snapshots/{id}/restore` | Restore snapshot |

#### Metrics Layouts

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/v1/metrics/layouts` | List metric layouts |
| `GET` | `/api/v1/metrics/layouts/{name}` | Get layout |
| `POST` | `/api/v1/metrics/layouts` | Create layout |
| `DELETE` | `/api/v1/metrics/layouts/{name}` | Delete layout |

#### Infrastructure (Redis/Cassandra)

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/v1/redis/status` | Redis status |
| `GET` | `/api/v1/redis/metrics` | Redis metrics |
| `GET` | `/api/v1/cassandra/status` | Cassandra status |
| `GET` | `/api/v1/cassandra/metrics` | Cassandra metrics |
| `GET` | `/api/v1/workers/stats` | Worker statistics |
| `GET` | `/api/v1/workers/list` | Worker list |

#### Remote Workers

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/remote/status` | Remote worker status |
| `POST` | `/api/remote/connect` | Connect to remote manager |
| `POST` | `/api/remote/start_workers` | Start workers |
| `POST` | `/api/remote/stop_workers` | Stop workers |
| `POST` | `/api/remote/disconnect` | Disconnect |

### WebSocket Channels

**Channels:**

| Path | Description |
|------|-------------|
| `/ws/training` | Stream metrics and state updates in real-time |
| `/ws/control` | Send commands (start, stop, pause, resume, reset) |
| `/ws` | Legacy WebSocket endpoint |

**Message Format:**

```python
{
    "type": "metrics" | "state" | "topology" | "event" | "control_ack",
    "timestamp": 1234567890.123,  # Unix timestamp in seconds
    "data": {...}  # Payload varies by type
}
```

**Threading Safety:**

```python
# From background thread -> async WebSocket
websocket_manager.broadcast_from_thread(message)

# From async context
await websocket_manager.broadcast(message)
```

**Backward Compatibility Rule:**

- Do not change existing payload keys without versioning
- Add new keys as optional
- Update dashboard consumers before changing contracts
- Add integration tests for all contract changes

---

## Code Style Reference

Relocated verbatim from `AGENTS.md` (P3 of the shared-session-memory plan) so it is read on demand rather than loaded into every session.

### File Headers

All Python files should include the standard project header:

```python
#####################################################################################################################################################################################################
# Project:       Juniper
# Sub-Project:   JuniperCanopy
# Application:   juniper_canopy
# Purpose:       Monitoring and Diagnostic Frontend for Cascade Correlation Neural Network
#
# Author:        Paul Calnon
# Version:       <version>
# File Name:     <filename>.py
# File Path:     <Project>/<Sub-Project>/<Application>/<Source Directory Path>/
#
# Created Date:  <date created>
# Last Modified: <date last changed>
#
# License:       MIT License
# Copyright:     Copyright (c) 2024,2025,2026 Paul Calnon
#
# Description:
#     <High level description of the current script>
#
#####################################################################################################################################################################################################
# Notes:
#     <Additional information about the script>
#
#####################################################################################################################################################################################################
# References:
#     <External information sources or documentation relevant to the script>
#
#####################################################################################################################################################################################################
# TODO :
#     <List of pending tasks or improvements for the script>
#
#####################################################################################################################################################################################################
# COMPLETED:
#     <List of completed tasks or features for the script>
#
#####################################################################################################################################################################################################
```

### Naming Conventions

- **Classes:** PascalCase (e.g., `DemoMode`, `WebSocketManager`)
- **Functions/Methods:** snake_case (e.g., `get_metrics_history`, `broadcast_from_thread`)
- **Constants:** _UPPER_SNAKE_CASE (e.g., `_MAX_EPOCHS`, `_DEFAULT_PORT`)
- **Private attributes:** Prefix with double underscore (e.g., `self.__private_data`)
- **Protected attributes:** Prefix with single underscore (e.g., `self._lock`)

### Metric Naming Standard

- Use snake_case for all metric names
- Prefix with `train_` or `val_` where relevant (e.g., `train_loss`, `val_loss`, `train_accuracy`, `val_accuracy`)
- Standard metrics: `epoch`, `step`, `loss`, `accuracy`, `learning_rate`
- Follow consistent naming across backend and frontend for interoperability

### Blocking Rules

- **No global mutable state without locks** - All shared state must use `threading.Lock()` for protection
- **Any long-lived collections must be size-bounded** - Use `maxlen` for deques, limit history buffers to prevent memory leaks
- **No synchronous network I/O inside `async def`** — canopy is a single-worker uvicorn; one blocking `requests` call stalls `/v1/health/live`. See [Event-loop I/O discipline (X7)](#event-loop-io-discipline-x7).

### Thread Safety

When writing concurrent code:

```python
import threading

class ThreadSafeClass:
    def __init__(self):
        self._lock = threading.Lock()
        self._stop = threading.Event()

    def update_state(self, value):
        """Thread-safe state update."""
        with self._lock:
            self.state = value

    def get_state(self):
        """Thread-safe state retrieval."""
        with self._lock:
            return self.state
```

### Async/Thread Communication

For calling async code from threads:

```python
import asyncio

# In async context (FastAPI startup)
event_loop = asyncio.get_running_loop()
websocket_manager.set_event_loop(event_loop)

# From background thread
websocket_manager.broadcast_from_thread(message)
```

For calling **synchronous** network I/O from an `async def` handler, hop off the loop. Do not
invoke the client on the coroutine:

```python
# Correct — the request thread blocks, the event loop does not
return await asyncio.to_thread(backend.get_status)

# Wrong — single-worker uvicorn: this stalls every route, including /v1/health/live
return backend.get_status()
```

See [Event-loop I/O discipline (X7)](#event-loop-io-discipline-x7) for the gate, the callgraph
instrument, and the constraints this idiom does **not** satisfy.

### Error Handling

```python
def robust_function():
    """Handle errors appropriately."""
    try:
        # Main logic
        result = some_operation()
    except ImportError:
        # Expected errors - silent or debug logging
        logger.debug("Optional module not available")
    except SpecificException as e:
        # Known errors - warning logging
        logger.warning(f"Known issue: {type(e).__name__}: {e}")
        return default_value
    except Exception as e:
        # Unexpected errors - error logging
        logger.error(f"Unexpected error: {type(e).__name__}: {e}", exc_info=True)
        raise
```

---

## Event-loop I/O discipline (X7)

Operator runbook for the X7 outage class. Not a P5 relocation — added 2026-09-04 after
slice 1b merged (`#566`) and slice 1a opened (`#567`). The resident one-line hazard lives in
[`AGENTS.md` § Hazards](../AGENTS.md#hazards-resident--do-not-relocate).

### What X7 is

Canopy is a **single-worker** uvicorn. A synchronous, retrying `requests` call inside an
`async def` handler holds the only event loop, so **every** route stalls — including
`/v1/health/live`, which touches no backend. Measured end-to-end:

| Condition | Observed latency |
| --- | --- |
| Healthy cascor | 5.7 ms |
| Cascor stopped (`ECONNREFUSED`) | 3.0 s (retry backoff sleep; closed by slice 1b) |
| Cascor hung | **123.12 s** (`timeout × (retries + 1) + backoff`) |
| Recovery after cascor returns | 5.1 ms, no canopy restart |

This is a recurrence of SEC-F20: the first fix shipped a comment and no test.

### Slices

| Slice | Role | Status |
| --- | --- | --- |
| **1b** | Bound per-call cost (`timeout=30`, `retries=0`) instead of inheriting the client defaults (`timeout=30`, `retries=3`) | Merged `#566` |
| **1a** | Move every remaining synchronous network call off the event loop | `#567` — this is the slice that **closes X7** |
| **1c** | Status cache + classifier | Landed (`#578`) |
| **1d** | Admission control (constraint C4) | Landed (`#581`) |

Slice 1a ships **bare** `asyncio.to_thread`. That is acceptable only because 1b already
bounds per-call cost. **C4 (bounded concurrency) is deferred to 1d**, not satisfied here.

### Correct idiom

Two shapes the committed gate recognises as offloaded:

```python
# Bare-attribute offload — the backend call is an Attribute, never a Call
return await asyncio.to_thread(backend.get_status)

# Named closure handed to to_thread
def _fetch():
    return backend.get_status()
return await asyncio.to_thread(_fetch)
```

Do **not** write `return backend.get_status()` inside `async def`. Do **not** "fix" one
site by adding a module-global exemption for the expression `backend.get_status` — that
was the unsound draft that would have certified a partial fix as complete (offloading
one site hid every other, including the three health endpoints). Exemption is
**site-local** only: calls inside a closure that is itself handed to an offloader.

### Client budget (slice 1b, on `main`)

`BackendConstants` names the budget the adapter must pass explicitly:

- `CASCOR_CLIENT_TIMEOUT_SECONDS = 30.0` — kept at the client default; canopy's slowest
  legitimate operation (`/api/train/restart`) budgets 30 s.
- `CASCOR_CLIENT_RETRIES = 0` — the load-bearing half. urllib3 backoff is pure `sleep`
  on the calling thread. Measured 3.005 s → 0.002 s per `ECONNREFUSED`. Canopy re-polls
  on its own interval, so client-level retries buy nothing and duplicate non-idempotent
  verbs (`RETRY_ALLOWED_METHODS` includes POST and DELETE).

Pinned by `src/tests/regression/test_x7_client_budget.py` (T-B1 refused-call milliseconds;
T-B2 a 503 is attempted once). Dropping the keywords silently restores the inherited
`retries=3` defaults.

### Structural gate (slice 1a)

`src/tests/regression/test_x7_off_loop_discipline.py` asserts the count is **zero**. It is
a gate, not a sample.

- **Reads `main.py` only.** A green result is not proof that 1a is complete.
- **Provenance resolution, not name matching.** The bare name `client` is bound to the
  cascor client, redis, cassandra, *and* an `httpx.AsyncClient`. Name-matching is the
  same flaw that makes `ruff --select ASYNC` report "All checks passed!" against these
  sites: ruff matches a hardcoded list of callee names and cannot see
  `backend.get_status()`.
- **Closure-aware.** A naive lexical scan reports the correct idiom as unguarded.
- **Transitive `HELPER` bucket.** A bare call to a module-level sync function whose body
  reaches the network (`_extract_meta_params`, `_seed_training_state`) is the same defect.
  `census()` accepts an optional AST so the rule is proved to *fire* against a synthetic
  dirty module, not only proved quiet against a file that happens to be clean.
- **`UNRESOLVED` fails.** An unaudited receiver is how a check goes quietly wrong.

Verified in-process (not offloaded): `backend.get_synced_state`,
`backend.set_state_update_callback`, `backend._demo.get_network`,
`backend._demo.get_current_state`. Offloaded despite being in-memory today:
`get_stream_health` (uniformity — an exemption would need re-verifying on every edit).

Four sites outside `main.py` are invisible to this gate and were found by the callgraph
below: `CascorServiceAdapter.connect` → `is_alive()`, `_relay_loop` →
`extract_network_topology()` (measured **123 s blocked per 183 s with no user present**),
and `ServiceBackend.initialize` → `attach_to_existing()` / `CascorStateSync.sync()`.
`initialize()` is on the **request path**: `_swap_backend` awaits it when the operator
changes model at runtime.

### Behavioural tests (T-A2 / T-A3 / T-A4)

`src/tests/regression/test_x7_loop_responsiveness.py` proves the property the structure
is supposed to buy: **while an upstream is slow, canopy still answers**.

| Id | Assertion |
| --- | --- |
| **T-A2** | 3 concurrent `GET /api/status` against a stub whose `get_status` records the thread it runs on and holds until the event loop releases it; the loop answers 10 `GET /v1/health/live` probes while the call is held, then releases it. Asserts the call ran **off the loop thread** and was **released by the loop**. No latency deadline: a whole-process stop (a full garbage collection, say) only delays the release, and `HOLD_SECONDS = 10` bounds only a loop that cannot run at all |
| **T-A3** | Vacuity guards: the driver reached the backend (counted at the stub) and answered with the stub's result; every probe answered 200 while the slow call was held; the identical harness **catches** a deliberately un-offloaded control route (call on the loop thread, unreleased) and a control route whose loop waits synchronously for a worker's result (unreleased) |
| **T-A4** | 8 threads × 4 uniquely-tagged requests against a local echo server: no cross-talk, one shared `Session`, headers unchanged afterwards |

Not marked `slow`: the coverage gate runs `-m "not slow"`, so the marker would take these
tests out of `ci.yml`'s unit lane. A passing run of the file takes about a second;
`HOLD_SECONDS` is only waited out by a test that is about to fail.

**T-A4 corrects constraint C5 on evidence.** C5 called for a `threading.local()` session
because a shared `requests.Session` must not be used from multiple threads, and 1a
removes the accidental protection the blocked loop provided (concurrency was pinned at
1). `JuniperCascorClient` mutates session state **only in `__init__`**; `_request` passes
method/url/json/params/timeout as arguments. What is shared is the `HTTPAdapter`'s
urllib3 pool, which is thread-safe and is why `pool_maxsize` exists. A thread-local
session would discard keep-alive across the executor. If per-request session mutation is
ever added upstream, T-A4 fails and C5's original remedy becomes the right one.

### Adapter callgraph (outside the gate)

```bash
python util/ad-hoc/2026-09-04_async_blocking_callgraph.py
python util/ad-hoc/2026-09-04_async_blocking_callgraph.py --all   # include adjudicated
```

A taint-propagating call graph over canopy plus `juniper-cascor-client` and
`juniper-data-client`. Exit status is always 0: this is an **instrument**, not a gate.
**Run it when touching the adapter.**

Constraints:

- Requires a sibling `juniper-cascor-client` checkout. The script walks up from the repo
  (including worktrees) and **exits** if the sibling is missing. A missing corpus is the
  worst failure: every adapter method looks pure and the census prints a confident `0`.
- Resolution is by bare method name and over-reports (`close()` collapses). Read every
  hit; the in-file `ADJUDICATED` table records verdicts already reached.
- Its first draft rooted receiver chains at `self`, seeded nothing, and printed `0` over
  a file with 52 known sites. That bug and the reason are recorded in the script.

### Operator commands

```bash
# Slice 1b — client budget (on main)
cd src && pytest tests/regression/test_x7_client_budget.py -v

# Slice 1a — structural gate + behavioural tests (landed with #567)
cd src && pytest tests/regression/test_x7_off_loop_discipline.py tests/regression/test_x7_loop_responsiveness.py -v

# Adapter-wide census (needs sibling client checkouts)
python util/ad-hoc/2026-09-04_async_blocking_callgraph.py
```

### Pitfalls

- `ruff --select ASYNC` (the CI-blocking "Async-route audit (BUG-JD-10 class)" hook)
  cannot see this class. A green ruff run is not evidence the loop is safe.
- Do not mark the X7 behavioural tests `slow`. Coverage would drop them.
- Do not treat a green `main.py` gate as "1a done" after editing
  `cascor_service_adapter.py` or `service_backend.py`.
- Do not add a module-global expression exemption. Site-local only.
- `/v1/health/live` is the canary (`{"status": "alive"}`). `/v1/health` and `/api/status`
  reach the backend and must be offloaded; `/v1/health/ready` probes dependencies via
  async `probe_dependency`.
- Do not time a responsiveness test. A latency counts every moment the loop thread did not
  run, and a full garbage collection stops every thread: observe where the slow call runs and
  whether the loop runs while it is held, as T-A2 and `test_x7_sites_outside_main_gate.py` do.

Design of record (juniper-ml, revision 4):
`notes/JUNIPER_2026-09-03_JUNIPER-CANOPY_X7-EVENT-LOOP-BLOCKING-REMEDIATION-DESIGN.md`.

---

## Cascor status cache (X7 slice 1c)

Operator runbook for the incoming status cache (`#578`). Slice 1a (on `main` as `#567`)
already moved every blocking call off the event loop, so canopy answers HTTP under a dead
upstream. It did **not** reduce the number of upstream calls, and it did **not** make an
unreachable backend legible. 1c does both, and is droppable without reopening X7.

The module is `src/backend/status_cache.py`, landed with `#578`.

The resident one-line hazard lives in
[`AGENTS.md` § Hazards](../AGENTS.md#hazards-resident--do-not-relocate). Off-loop
discipline (slices 1a / 1b) is a **different** gap; its runbook landed via
the docs consolidation `#583` (`#568` was closed superseded).

### What 1c buys

| Constraint | Meaning |
| --- | --- |
| **C2** | One background task polls cascor; every browser tab polling `/api/status` costs **zero** upstream calls. |
| **C6** | An unknown backend is never presented as a fresh negative. With no OK ever seen, the body omits `is_training` rather than passing through the adapter's `{"is_training": False, "error": …}`. |
| **C7** | Health surfaces (`/v1/health`, `/api/health`, `/v1/health/ready` `details`) gain additive `backend_status` / `backend_status_stale` / `backend_status_age_seconds` in **service mode only**. Status codes are unchanged: an upstream outage stays 200 / degraded. |
| **C9** | Every non-fresh read carries `stale` and `age_seconds`. |

`/v1/health/ready` is otherwise left alone. `is_training_active()` keeps its `bool`
contract — widening it to a tri-state was measured to open all five 409 interlocks.
Staleness is reported **beside** the boolean, not smuggled into it.

Demo and recurrence backends get **no** cache: they answer `get_status()` from memory, so
there is no upstream call to amortise.

### Intervals (derived, not chosen)

| Constant | Value | Why |
| --- | --- | --- |
| `REFRESH_INTERVAL_SECONDS` | 1.0 s | Tightest consumer is the 15 s healthcheck with a 5 s budget; the dashboard fast lane is also 1.0 s. |
| `STALE_AFTER_SECONDS` | 5.0 s | The probe budget. A value older than a probe's deadline is not fresh *to that probe*. |
| `UNKNOWN_AFTER_SECONDS` | 30.0 s | The longest probe interval. Past this with no attempt, the cache admits it has no recent knowledge. |

**Single-flight is structural, not enforced.** The loop awaits its fetch and *then*
sleeps, so a second tick cannot begin while one is in flight — there is no lock to get
wrong. The same ordering is **self-limiting**: a 30 s timeout yields a 1/31 Hz poll, not
a pile of 1 Hz calls. That is why there is **no backoff** (design OQ-X2): backoff would
only delay recovery detection, which is what the status bar exists to show.

### Classifier

`classify(raw)` is pure and total — every input, including `None` / `[]` / a bare
string, lands in exactly one class. An exception here would kill the refresher and freeze
the last verdict (machinery-fails-green).

The predicate is canopy's own `CascorServiceAdapter.is_cascor_nested` (positive detection
of cascor's nested structure). An earlier draft keyed on `is_training`, which appears
**only on the failure path**, and misclassified 7 of 20 measured healthy shapes as
UNREACHABLE.

| Class | When | Status-bar label |
| --- | --- | --- |
| `ok` | Nested cascor shape, no truthy `error` | Payload (`Running` / `Stopped` / …) |
| `unreachable` | Reached an answer, and the answer is bad — including a **half-dead 200** (dict, no `error`, not cascor-shaped) | **Unreachable** |
| `indeterminate` | Call was **skipped** (`"circuit open"` in `error`) | **Unknown** |

`INDETERMINATE` is not a hedge. An open breaker means the tick observed nothing.
Reporting UNREACHABLE would claim evidence that was never gathered.

### Dedicated breaker

The refresher calls `adapter.get_training_status_for_refresh()`, **not**
`get_training_status()`. The shared `_cb` fronts five call sites; five failing
`get_network_data()` calls would otherwise freeze this cache for the full 60 s recovery
timeout **against a healthy upstream**. The dedicated breaker is named
`BackendConstants.STATUS_CIRCUIT_BREAKER_NAME` (`"cascor-status"`). Same threshold /
recovery as the shared breaker; a second *instance*, not a second name for the first
one (`CircuitBreaker` keeps state per instance).

### Route the class, not the payload

`dashboard_manager` renders "Unreachable" from a truthy `error` (the PR `#340` branch).
On a half-dead 200 that branch does not fire and the elif chain renders **"Stopped"** —
indistinguishable from a healthy idle backend. So the cache publishes `status_class` and
the UI renders the class. Mutation-checked: removing the class routing makes T-C2 fail
with `'Stopped' == 'Unreachable'`.

Every non-OK `/api/status` body still carries a truthy `error` so a UI that has not been
taught about `status_class` keeps the `#340` branch. The half-dead 200, which has no
error of its own, gets one synthesised.

### Two guards the design implies

- **A refresher that dies** would leave the last verdict frozen. `current_class()` ages
  out on the last **attempt**, not the last success. Past `UNKNOWN_AFTER_SECONDS` with no
  attempt, the honest answer is INDETERMINATE.
- **C6 with no OK ever seen.** The body omits `is_training`. Passing through the
  adapter's `{"is_training": False, "error": …}` is how a cache invents "not training"
  during a live run whose status call merely failed.

A raising fetch is UNREACHABLE, not a reason to stop polling. A raising Prometheus sink
is logged and swallowed — observability must not kill the refresher it observes.

### `/api/status` envelope (service mode)

```json
{
  "is_training": true,
  "is_running": true,
  "status_class": "ok",
  "stale": false,
  "age_seconds": 0.2
}
```

Never-OK body (C6): `status_class`, `stale: true`, `age_seconds: null`, a truthy
`error`, and **no** `is_training`.

### Health extras (C7)

Additive, service-mode only:

| Field | Source |
| --- | --- |
| `backend_status` | `status_class` (`ok` / `unreachable` / `indeterminate`) |
| `backend_status_stale` | `stale` |
| `backend_status_age_seconds` | `age_seconds` |

### Prometheus (registered, not yet observable)

`juniper_canopy_backend_status_class{status_class=…}` is one gauge per class (0 or 1),
so an alert reads `{status_class="unreachable"} == 1` without knowing an ordinal.
`JUNIPER_CANOPY_METRICS_ENABLED` defaults `false` and gates both the middleware and the
`/metrics` mount; `/metrics` also sits behind the trusted-IP allowlist. Enabling that
pair is a later PR. Design §5.6 binds acceptance to the **status bar** for exactly this
reason.

### Tests (landed with `#578`)

`src/tests/regression/test_x7_status_cache.py`.

| Id | Assertion |
| --- | --- |
| **T-C1** | Table-driven classifier census over observed shapes, plus a vacuity guard that the table exercises all three classes |
| **T-C2** | Half-dead 200 → "Unreachable", plus a vacuity guard that the same body *without* the class still renders "Stopped" |
| **T-C3** | Dedicated breaker: five failing `get_network_data()` calls open the shared breaker and leave the status breaker closed |
| **T-C4** | Staleness contract, never-OK omits `is_training`, dead refresher ages out, single-flight peak is 1, prompt/idempotent stop, raising sink cannot kill the loop |

cd src && pytest tests/regression/test_x7_status_cache.py -v

- Do not hand the status bar a raw payload. That re-creates PR `#340` on a half-dead 200.
- Do not share `_cb` with the refresher. Isolation is T-C3.
- Do not invent `is_training: False` on a never-OK cache. That is C6.
- Do not age out on last success. A dead refresher would stay green forever.
- Do not widen `is_training_active()` to a tri-state. Report staleness beside it.
- Do not claim the Prometheus gauge is watched. It is registered; it is not yet a channel.
- Slice **1d** (admission control) is where C4 — bounded concurrency — actually gets
  satisfied. 1a and 1c both still ship bare offload.

Design of record (juniper-ml):
`notes/JUNIPER_2026-09-03_JUNIPER-CANOPY_X7-EVENT-LOOP-BLOCKING-REMEDIATION-DESIGN.md` §5.3 / §5.6.

---

## Replay index contract

Operator runbook for the Snapshots **Replay** tab (`ReplayPlayerPanel` in
`src/frontend/components/replay_player_panel.py`). This is not the metrics-panel replay
bar; that path is [CASCOR_BACKEND_MANUAL § Metrics Panel Handler Contract](cascor/CASCOR_BACKEND_MANUAL.md#metrics-panel-handler-contract-service-mode).

F-CANOPY-059 (canopy#694) made `render_session` accept cascor's dict `range`.
F-CANOPY-056 (canopy#696) made a control result land on the session and made Stop clear
it. Those two fixes also made a third bug reachable: every session paint re-enters
`queue_control`. canopy#697 is the index arithmetic and the echo guard below. A tree
before it (`3cc4fdb`, #697's parent) behaves as the "Before #697" column.

### Two ends

A measured cascor session of 12 frames uses indexes `0..11`.

| Field | Meaning | Full-history example |
| --- | --- | --- |
| `session.range` dict | Exclusive `[start, end)` from cascor `set_range` / `state_summary()` | `{"start": 0, "end": 12}` plays every frame |
| `time_index.snapshot_window.end_epoch` | History **length** (`_compute_snapshot_window` on cascor) | `12` → last index `11` |
| Scrubber and range slider | Inclusive | min `0`, max `11`, full range `[0, 11]` |
| Legacy `range` list or tuple | Canopy's own inclusive pair. Do not subtract 1 | `[4, 8]` stays `[4, 8]` |
| Legacy `window.end_epoch` | Already the last index (`length - 1`). Do not subtract 1 | |

`_session_window` returns the inclusive `(first, last)` pair the sliders use.

- No session: `(0, 1)`.
- A present `time_index.snapshot_window`: `last = end_epoch - 1`, then `max(first, last)`. A window with `end_epoch == 0` stays `(0, 0)`. A unified window that omits `end_epoch` defaults it to `start + 1` before that subtraction, so the last index equals `start`.
- Legacy `window` only (no unified window): `end_epoch` is already the last index, falling back to `length - 1`. An `end` below `start` is clamped up to `start`.

`_session_range(raw, start, end)` returns an inclusive `[lo, hi]` clamped into that window.

- Dict with both `start` and `end`: `hi = int(end) - 1`.
- Length-2 list or tuple: both ends are already inclusive.
- Anything else, or a non-numeric value: the full window.

`queue_control` sends a user range as `{"action": "range", "params": {"start": lo, "end": hi + 1}}`. Frames 3 through 8 go out as `end: 9`. The last frame (11 of 12) goes out as `end: 12`, which equals the length and is inside what cascor accepts.

The local fallback in `_merge_session` (no usable `result` in the response) stores that outbound pair in cascor's dict shape, `{"start", "end"}` with the exclusive end, on the nested summary when the session has one. The next render subtracts 1 once, so the slider shows the range the user chose. Storing those outbound numbers as a list would show the upper end one past the frame the user chose, because a list is read as already inclusive and skips the subtraction.

Worked round trip, 12 frames:

| User slider | Outbound `params` | Cascor echo | Slider after render |
| --- | --- | --- | --- |
| `[3, 8]` | `{"start": 3, "end": 9}` | `{"start": 3, "end": 9}` | `[3, 8]` |
| `[3, 11]` | `{"start": 3, "end": 12}` | `{"start": 3, "end": 12}` | `[3, 11]` |
| `[0, 11]` | `{"start": 0, "end": 12}` | `{"start": 0, "end": 12}` | `[0, 11]` |

### Render echoes queue nothing

`render_session` writes the scrubber, speed, and range values whenever the session store changes. Those three properties are Inputs of `queue_control`. The session store is State, not Input. So a paint fires `queue_control` with the values just written.

`queue_control` returns `dash.no_update` when that value already matches the session:

| Input | Treat as an echo when |
| --- | --- |
| Scrubber | `int(value)` equals `_session_current_index`: `time_index.current` on the stored block when `time_index` is a dict, otherwise top-level `current_epoch` |
| Speed | `float(value)` equals the summary `speed`. A missing speed is `SPEED_DEFAULT` (`1.0`) |
| Range | Inclusive `[lo, hi]` equals `_session_range` of the summary's `range` over the current window |

Compare inclusive values to inclusive values. Do not compare the slider to the outbound exclusive end.

A real change still queues. Scrubber `3` seeks `{"action": "seek", "params": {"time_index": 3}}`. Speed `4.0` sends `{"action": "speed", "params": {"value": 4.0}}`. Play, pause, and stop still key off `n_clicks`.

The callback-graph cycle stays. `src/tests/unit/frontend/test_f048_replay_cycle.py` exempts it as `can015-replay-player-control-loop`: session store → scrubber / range / speed values → `queue_control` → control trigger → `dispatch_control` → session store (`allow_duplicate`). The exemption names the graph. It does not stop the POST. The equality guard does. The exemption's comment still marks the chain unmeasured live; #697 pinned the Python callbacks and left the exemption in place.

### Before and since canopy#697

| | Before #697 (`3cc4fdb`) | Since #697 |
| --- | --- | --- |
| Dict `range.end` | Shown and sent as the inclusive hi, so the last chosen frame sat outside `[start, end)` | Shown as `end - 1`; sent as `hi + 1` |
| `snapshot_window.end_epoch` | Used as the last index, so both sliders offered one position cascor clamps away | Last index is `end_epoch - 1` |
| Scrubber, speed, or range painted by `render_session` | `queue_control` POSTed again; the result wrote the session again | `dash.no_update` when the value matches the session |
| Local range fallback | List `[start, end]` of the outbound numbers | Dict `{"start", "end"}` with the exclusive end |

Before #697, `_session_range` already accepted the dict (the #694 fix) but copied `end` through unchanged, and its docstring named the list shape as what `_merge_session` stored. #697 made it subtract 1 from the dict `end` and changed that store to the dict.

### Tests

`src/tests/unit/frontend/test_replay_range_end_and_echo.py` landed with #697 (13 tests). Nine fail on its parent `3cc4fdb`. Four pass there on purpose: the round trip (the parent is wrong in both directions, so the two errors agree), the zero-length window, and the two tests that a real scrubber or speed change still queues. Per-class pins: [TESTING_REFERENCE.md § Replay index contract](testing/TESTING_REFERENCE.md#replay-index-contract).

The same PR retargeted fixtures that encoded the old off-by-one: `test_f059_replay_range_dict.py`, `test_f056_replay_control_envelope.py`, `test_replay_player_panel.py`, `test_replay_player_panel_gate_coverage.py` (the outbound end), and `test_p2_wave_batch_a.py` (a window whose `end_epoch` disagreed with its `length`).

```bash
cd src && pytest tests/unit/frontend/test_replay_range_end_and_echo.py -v
```

### Pitfalls

- Do not send the slider's inclusive hi as cascor's `end`. Frame `hi` is then outside `[start, end)`.
- Do not subtract 1 from a legacy list range or from legacy `window.end_epoch`. Only the dict `end` and the unified `snapshot_window.end_epoch` are exclusive counts.
- Do not drop the equality guard. The slider values are Inputs of `queue_control`. Without it, every session write POSTs, and the result writes the session again.
- Do not compare the slider to the outbound exclusive end. The guard compares inclusive to inclusive.
- Do not store the fallback range as a list of the outbound numbers. The reader treats a list as already inclusive.
- A missing session is `(0, 1)`. A present window with `end_epoch == 0` is `(0, 0)`. The `max(first, last)` clamp is what keeps `0 - 1` from becoming a negative index.
- The scrubber echo compares the block's `time_index.current`, not the inner summary's `time_index` (on a measured cascor payload that inner value is an int).

---

## Recurrence fit refusal and in-sample scores

How a refused recurrence fit reaches the operator, and what the one-shot regression card's numbers are. Landed with canopy#702 (W0.5 / F-C1, W0.7).
The 401/403 and 429 wording and the 480-character hover bound came with canopy#722: see [Recurrence key, restored model, and service version](#recurrence-key-restored-model-and-service-version).
canopy 0.8.1 and earlier predate both, and canopy#651 as well: a failed fit there shows a bare `Failed`, its message carries no `detail`, and the card is titled `Recurrence (LMU) — final regression metrics`.

Recurrence does not use the [cascor status cache](#cascor-status-cache-x7-slice-1c). `/api/status` serves `RecurrenceBackend.get_status()` directly.

### The message

`RecurrenceServiceAdapter._parse` (`src/backend/recurrence_service_adapter.py`) raises a typed error whose message names the status code, method, and path. On a 4xx it appends the reply's `detail` after a colon and a space. That covers every 4xx branch: the 409 (`recurrence training already in progress (<method> <path>)`), the 401/403 (the key remedy), the 429 (after its `Retry-After` wait), and the generic one. `body` stays the raw response text.

| Body | What is appended |
| --- | --- |
| `{"detail": "<text>"}` | that text, with whitespace runs collapsed to single spaces |
| `{"detail": [{"loc", "msg", ...}, ...]}` | `loc -> msg` pairs, separated by a semicolon and a space. A list `loc` is dotted (`body.dataset.params.symbols.0`). `input` is left out |
| any other `detail` | `str(detail)` |
| non-JSON, a non-object, or a missing, null, or blank `detail` | nothing; the message keeps the branch's own wording |

The rendered detail is at most 300 characters (`_DETAIL_MAX_CHARS`). A cut ends with `…`. A detail of exactly 300 is kept whole. Reading the body never raises and never changes which typed error `_parse` raises, including a body deep enough that `response.json()` raises `RecursionError`.

The gate is `httpx.codes.is_client_error` (400–499). The same `_parse` answers every adapter call (`GET /v1/training/status`, `GET /v1/health` and `GET /openapi.json` too). The fit the status bar shows is `POST /v1/train`.

A non-finite training matrix from the service looks like this, and it fits in the 120-character label (104 characters):

```text
recurrence service error 422 on POST /v1/train: invalid dataset: X_train has non-finite values (NaN/Inf)
```

### A 5xx `detail` stays off the operator surfaces

A 5xx message stays `recurrence service error <code> on <method> <path>`. The service's `detail` is not appended.

On this service a 5xx `detail` can relay the recurrence process's own upstream exception.
juniper-recurrence `map_data_error` answers a juniper-data client failure with
`502 data fetch failed: {exc}`, and juniper-data-client 0.5.0 can include a refused
header value in that text. `completion_reason` is what an anonymous `GET /api/status`
returns. Leaving the 5xx `detail` off the message keeps that header value off the
status field and off the WARNING. The raw body remains on the exception object and is
not copied into either.

`RecurrenceBackend._run_fit` (`src/backend/recurrence_backend.py`) stores `outbound_error_text(exc)` (`src/outbound_errors.py`) as `completion_reason` and logs `recurrence fit failed (status=<code>): <message>`.
A status-bearing error passes as `str(exc)`, which includes a 4xx `detail`. A transport failure has no integer `status_code`, so `completion_reason` is the exception type name (`RecurrenceServiceUnavailableError` or `RecurrenceServiceTimeoutError`) and the WARNING logs `status=None`. The log line can still carry the transport text.
A read timeout on `POST /v1/train` is the exception. Since W1.5 that fit is followed on the service's status, and `completion_reason` is the outcome's reason: see [Recurrence fit identity, timeouts, and one caller per service](#recurrence-fit-identity-timeouts-and-one-caller-per-service).

### Status bar

Visible text is `Failed — <label>`. The label is the reason on one line, cut at 120 characters with `…` (`DashboardManager._COMPLETION_REASON_MAX_CHARS`).
A fit whose outcome canopy could not establish (W1.5, `outcome_unknown` on `/api/status`) reads `Unknown — <label>` in amber, cut and hovered the same way.

When that cut drops the tail, `top-status-display` renders an `html.Span` whose `title`
is the same reason, flattened the same way and cut at 480 characters
(`_FAILURE_REASON_TOOLTIP_MAX_CHARS`). Hover shows it. The tooltip is the reason alone,
without the leading `Failed —`. A reason the label already holds stays a plain string.
`Completed` and `Running` never get this tooltip, including a long free-text
`completion_reason` on a completed run. The `· partial data` mark stays on the visible
children. The tooltip is still the reason.

The bound is sized from the adapter's longest wording: the 401/403 remedy on `POST /v1/train`, 174 characters before its `detail` (arithmetic in [A refused key names the variables](#a-refused-key-names-the-variables)). `test_the_tooltip_holds_every_reason_the_adapter_can_build_uncut` builds the longest reason through the real `_parse` for 400, 401, 403, 404, 409, 422, and 429, and `test_the_tooltip_holds_a_rate_limited_reason_with_its_wait_uncut` does the same for a 429 that carries its wait.

The Span is the children of the existing status Output. The callback's output list is unchanged, so a later status does not keep a stale title.

### In-sample regression card

The card title is `Recurrence (LMU) — in-sample (train split) regression metrics`, over the caption `Computed on the training split the fit saw; not a held-out score.` R², RMSE, MSE, MAE, and Loss are the `final_metrics` fields from `POST /v1/train`, which scores the training split the fit saw. Each is shown to four decimals, or `--` when absent. The waiting state is the spinner text `Awaiting recurrence (LMU) fit result…` and claims no scope.

`RecurrenceTrainResult` copies `final_metrics`, `n_epochs`, `stopped_reason`, and `dataset` only. An extra `metrics_scope` key on the train JSON is ignored. The card does not read that key; the title is fixed in `MetricsPanel._build_oneshot_result` (`src/frontend/components/metrics_panel.py`). There is no held-out score.

API callers get the same 4xx/5xx rule from [`docs/api/API_REFERENCE.md` § Upstream Failures](api/API_REFERENCE.md#upstream-failures).

### Read a failed fit

```bash
curl -s http://127.0.0.1:8050/api/status | python -m json.tool
# completion_reason on a failed recurrence fit
```

A 4xx `detail` is on that field and at the end of the status-bar label; hover when the label ends in `…`. A 5xx field has no `detail`: read the recurrence service's own log for why.

### Tests

| File | What it pins |
| --- | --- |
| `src/tests/unit/test_recurrence_service_adapter.py` | `TestServiceDetailInTheMessage`; `test_train_tolerates_a_response_key_it_does_not_know` |
| `src/tests/unit/backend/test_recurrence_backend.py` | `TestA422DetailReachesTheOperator` |
| `src/tests/unit/frontend/test_completion_reason_status_bar.py` | `TestFailedRecurrenceFitReason`, `TestA422ReachesTheStatusBar` |
| `src/tests/unit/test_recurrence_oneshot_result.py` | `TestTheCardSaysInSample` |
| `src/tests/unit/test_outbound_errors.py` | a 4xx detail passes through; a 5xx detail that relays a refused header value does not |

```bash
cd src && pytest tests/unit/test_recurrence_service_adapter.py \
  tests/unit/backend/test_recurrence_backend.py \
  tests/unit/frontend/test_completion_reason_status_bar.py \
  tests/unit/test_recurrence_oneshot_result.py \
  tests/unit/test_outbound_errors.py -q
```

### Pitfalls

- Leave a 5xx `detail` off the message. Appending it puts the service's upstream exception text, which can quote a header value, onto `completion_reason`.
- Leave a validation item's `input` out of the rendered detail. It echoes the request onto a status line `GET /api/status` returns.
- Read the regression card as a training-split score. The title change did not add a held-out number.
- Keep the tooltip as the Span's `title`. A new Output would have to be cleared on every other return path or a failure tooltip would survive into the next run.
- A 4xx body with no usable `detail` keeps the branch's own wording: the status code, method, and path, plus the key remedy on a 401/403 and the wait on a 429. That is the message when the body has nothing to show.

---

## Recurrence key, restored model, and service version

Landed with canopy#722 (W1.6 / W1.7, plan findings F-C5 through F-C8). canopy 0.8.1 and earlier say `check recurrence_api_key` on a 401/403, raise a plain `RecurrenceServiceError` on a 429, know no `restored` state, and seed the recurrence model with `version="0.1.0"`.

Primary code: `src/backend/recurrence_service_adapter.py`, `src/model_registry.py`, `src/settings.py` (`_check_recurrence_api_key`), `src/frontend/dashboard_manager.py` (status-bar bounds), `src/backend/recurrence_backend.py` (`completion_reason` via `outbound_error_text`).

### A refused key names the variables

A 401 or 403 raises `RecurrenceServiceAuthError`. The message names the variables that set the outbound `X-API-Key`:

`recurrence service rejected the request (401 on POST /v1/train) — set JUNIPER_CANOPY_RECURRENCE_API_KEY or JUNIPER_CANOPY_RECURRENCE_API_KEY_FILE to a key the service accepts`

That prefix is 174 characters. A 4xx `detail` is still appended after a colon and a space (300 characters, same rule as a 422). The status bar shows 120 characters of `completion_reason` (`_COMPLETION_REASON_MAX_CHARS`), so the visible line shows the first variable whole and stops inside the second (`… or JUNIPER_CANO…`). Hover holds the rest, up to 480 characters (`_FAILURE_REASON_TOOLTIP_MAX_CHARS`). 174 plus the two-character separator plus a 300-character detail is 476, inside that hover bound.

`Settings` resolves the key in this order. Within each name, the `_FILE` form is read first:

1. `JUNIPER_CANOPY_RECURRENCE_API_KEY_FILE`, else `JUNIPER_CANOPY_RECURRENCE_API_KEY`
2. `JUNIPER_RECURRENCE_API_KEY_FILE`, else `JUNIPER_RECURRENCE_API_KEY`

The 401 text names the canopy-prefixed pair. The shared pair still applies when the prefixed pair is unset. Settings are read at startup, so restart canopy after changing either.

### A 429 carries Retry-After

A 429 raises `RecurrenceServiceRateLimited`, a subclass of `RecurrenceServiceError`. When the reply sends `Retry-After`, the message carries that value before the `detail`:

`recurrence service error 429 on POST /v1/train — retry after 30 s: Rate limit exceeded. Try again in 30 seconds.`

An all-digit value is followed by a space and `s`, as above. An HTTP-date is shown as sent. A missing or blank header omits the wait clause, and the message stays `recurrence service error 429 on <method> <path>` plus any 4xx `detail`. The header is flattened and cut at 64 characters (`_RETRY_AFTER_MAX_CHARS`). `retry_after` on the exception holds that value and is part of `args`, so pickle and copy keep it. `outbound_error_text` copies the message into `completion_reason`.

The dashboard polls canopy, not the recurrence service, and canopy calls the service rarely. A 429 usually means another client shares the service's key or address. The adapter describes that middleware as enabled at 60 requests a minute by default.

### Restored counts as a model

`GET /v1/training/status` reports `idle`, `trained`, or `restored`. `restored` is a model loaded from the snapshot `restored_from` names. `RecurrenceStatus.model_present` is true for `trained` and `restored` (`MODEL_PRESENT_STATES`).

A restored model is present and predictable. It does not mean a fit canopy asked for landed. The service reports no `final_metrics`, `stopped_reason`, or `events` for that model. The published juniper-recurrence 0.5.0 never sends `restored`. Those replies parse with `restored_from=None`.

Since W1.5, `RecurrenceServiceAdapter.train_outcome` reads `training_status()` after a train read timeout, and `model_present` alone is never its success rule. The backend's own `trained` flag is filled from this route only when the status names canopy's request as the producer of the model the service holds. See [Recurrence fit identity, timeouts, and one caller per service](#recurrence-fit-identity-timeouts-and-one-caller-per-service).

### The version is whatever the service reports

The recurrence seed in `MODELS` leaves `version` blank. `RecurrenceServiceAdapter.service_version()` reads a non-blank `version` from the `GET /v1/health` body when one is present, otherwise `info.version` from `GET /openapi.json`. juniper-recurrence 0.5.0 answers health with `{"status": "ok"}`, and it mounts no `GET /`, so the OpenAPI document is the path that answers. That route is open under juniper-service-core 0.5.0 and authenticated under 0.7.0. The adapter sends `X-API-Key` on both calls.

`refresh_model_versions` takes `{RECURRENCE_PROVIDER: adapter.service_version}`. It asks each source at most once per refresh and returns frozen specs with the answers baked in. Reading the tuple does not touch the network.

A source that raises, times out, or returns anything but a non-blank string yields `unknown (version lookup failed)` (`SERVICE_VERSION_UNAVAILABLE`) and a WARNING that names the failure. A model whose provider has no source keeps its spec. That is the blank seed when no service is configured. The lookup is HTTP. Call it with `asyncio.to_thread`, off the single-worker event loop.

Since W1.7's display half, startup and a recurrence selection refresh it in the background. `GET /api/selection` and `POST /api/model/select` carry it as `version`, and the sidebar's Active line shows it. See [The service's version is shown](#the-services-version-is-shown). The model table still does not read it.

Canopy imports no `juniper-recurrence-client`. The documented floor is `RECURRENCE_SERVICE_CONTRACT_FLOOR = "0.5.0"` in the adapter, and [`docs/api/API_REFERENCE.md` § Recurrence Service Contract (Recurrence Mode)](api/API_REFERENCE.md#recurrence-service-contract-recurrence-mode) names it.

### Tests

| File | What it pins |
| --- | --- |
| `src/tests/unit/test_recurrence_service_adapter.py` | `TestW16AuthRestoredRateLimit`, `TestServiceVersion` |
| `src/tests/unit/test_model_registry.py` | `TestRefreshModelVersions` |
| `src/tests/unit/backend/test_recurrence_backend.py` | `TestW16RemediesReachTheOperator` (the real adapter's 401 and 429 reaching `completion_reason`) |
| `src/tests/unit/frontend/test_completion_reason_status_bar.py` | the 480-character bound, and a 429 with its wait held uncut |

```bash
cd src
pytest tests/unit/test_recurrence_service_adapter.py \
       tests/unit/test_model_registry.py \
       tests/unit/backend/test_recurrence_backend.py \
       tests/unit/frontend/test_completion_reason_status_bar.py -q
```

### Pitfalls

- The Python field `recurrence_api_key` is not something an operator sets. The message names the environment variables.
- `state == "trained"` misses a model that was loaded from a snapshot. `model_present` is the check for "is there a model?".
- `restored` does not mean the fit canopy just started succeeded.
- The blank seed is not version `0.1.0`. A failed lookup reads `unknown (version lookup failed)`, which is a label, not an exception.
- `service_version()` raises when neither health nor OpenAPI names a version. `refresh_model_versions` catches that and returns the label above.
- A 429 with no `Retry-After` still means the window is closed. The message simply has no wait clause.

The 4xx `detail` suffix, the 5xx omission, the status-bar hover, and the in-sample regression card are in [Recurrence fit refusal and in-sample scores](#recurrence-fit-refusal-and-in-sample-scores).

---

## Recurrence fit identity, timeouts, and one caller per service

Landed with W1.5's canopy half (plan findings F-C4, F-CON1 and F-CON2) and W1.7's display half (F-C8). The plan is juniper-ml `notes/JUNIPER_2026-10-03_JUNIPER-RECURRENCE_EQUITIES-END-TO-END-AUDIT-AND-DEVELOPMENT-PLAN.md`. It builds on the service half, juniper-recurrence#192, which gives every lock-taking request an `operation_id`.

Before it, a fit whose reply outlived the adapter's 300 s read timeout was recorded `failed`, with the reason `RecurrenceServiceTimeoutError`. The service cannot cancel a fit, so it went on fitting, often to success, and it answered the next Start with a 409 that named nobody.

Primary code:

- `src/backend/recurrence_service_adapter.py`: `train`, `train_outcome` and `_parse`
- `src/backend/recurrence_backend.py`: `_run_fit`, `_follow_upstream` and `_settle`
- `src/main.py`: `_refresh_model_versions`, `_start_model_version_refresh` and `api_model_select`
- `src/frontend/dashboard_manager.py`: the `Unknown` status and the summary's version

### Every fit is named

`RecurrenceBackend._run_fit` mints `juniper-canopy-<uuid4 hex>` (`new_request_id`) and sends it as `X-Request-ID` on `POST /v1/train`. The service records it verbatim as the operation's `requested_by`. A reply that arrives carries the fit's `operation_id`, and `/api/status` reports it as `operation_id` while that result is shown.

### A timed-out fit is followed

Only `httpx.ReadTimeout` means the request reached the service (`RecurrenceServiceTimeoutError.reply_pending`). A connect, write or pool timeout never got that far, and it fails as before.

After a read timeout the backend stays `training`, with the phase `fitting (upstream)`. The status bar shows `Running`, phase `Fitting (Upstream)`. The backend calls `RecurrenceServiceAdapter.train_outcome(request_id)` every 5 s (`_RECONCILE_INTERVAL_S`) for up to 30 minutes (`_RECONCILE_TIMEOUT_S`). Start, reset and a model swap are refused meanwhile, as the service would refuse a second fit.

A read that fails outright, with no status at all, settles nothing on its own. Only the third such read in a row (`_RECONCILE_READ_ATTEMPTS`) settles the fit `unknown`, and any read that answers resets the count. One network blip during a long fit is no evidence that its outcome cannot be known.

| What one status read says | Outcome | `/api/status` | Status bar |
| --- | --- | --- | --- |
| `requested_by` is canopy's, state `training` | running | `training`, phase `fitting (upstream)` | `Running` |
| canopy's, and its operation produced the model the service holds (`model_operation_id == operation_id`) | succeeded | `trained`; metrics and `operation_id` from the status | `Completed — converged` |
| canopy's, state `failed` | failed | `failed`; worded as the request's own error, `reported by GET /v1/training/status after the request timed out` | `Failed — …` |
| unreachable (a transport failure), three reads in a row | unknown | `outcome_unknown: true`; `unknown (upstream unreachable): …` | `Unknown — …` (amber) |
| an HTTP error, or a body that is not JSON, three reads in a row | unknown | `unknown (upstream status unreadable): <the answer>` | `Unknown — …` |
| another operation, or another caller's `requested_by` | unknown | `unknown (another operation since): …` | `Unknown — …` |
| `idle`, with no operation on record | unknown | `unknown (no operation on record): …` | `Unknown — …` |
| canopy's, but the model held is not from it | unknown | `unknown (outcome not attributable): …` | `Unknown — …` |
| a service without operation identity (0.5.0) | unknown | `unknown (no operation identity): …` | `Unknown — …` |
| still running when the window closes, or at shutdown | unknown | `unknown (still running upstream): …` or `unknown (no longer followed): …` | `Unknown — …` |

The success rule lives in one place, `_classify_train_outcome`. `trained` alone may be another caller's fit. `RecurrenceStatus.model_present` is also true for a restored model, and a restore is never a fit: its `operation` is `restore`, and its id is its own. Neither is evidence that canopy's fit landed.

`unknown` is neither `failed` nor `completed`, and `has_network()` is false. Reset returns the backend to `idle`.

The reasons carry no transport text (#683). A failure's 5xx `detail` is left off, by the same rule as a direct failure. The exception behind an unreadable status goes to the log only.

### A busy 409 names its holder

juniper-recurrence#192 sends a busy 409's `detail` as an object (`BusyDetail`). The adapter parses it into `RecurrenceTrainInProgressError.holder`, and the message carries a remedy and then the holder, the way a 429 carries its wait:

`recurrence training already in progress (POST /v1/train) — retry when it ends (a fit cannot be cancelled), or give canopy a service of its own: a training run is already in progress (train operation … since …, requested by …, dataset …)`

Each relayed field is flattened and cut at 64 characters, and the holder part at 300. The longest message is 444 characters, inside the 480-character hover.

The published 0.5.0 sends the bare string `a training run is already in progress`. That reads exactly as before, and `holder` is `None`. A 409 object that names no holder, such as `/v1/predict`'s `expect_operation_id` mismatch, is not parsed as one.

### One caller per service

A recurrence service is exclusively owned by one caller at a time. It has one process-wide lock, one in-memory model and one snapshot directory. Canopy and a CLI experiment suite pointed at the same listener get each other's 409s and score each other's models.

The runbook, with the port ranges that keep callers apart, is the service's own: [juniper-recurrence README § One caller per service](https://github.com/pcalnon/juniper-recurrence/blob/main/juniper-recurrence/README.md#one-caller-per-service). On canopy's side:

- Point `JUNIPER_CANOPY_RECURRENCE_SERVICE_URL` at a service that no suite or other client uses. The juniper-ml experiment launcher's per-run services (ports 8260–8289) belong to the suites.
- Read a 409's `requested_by`. An id starting `juniper-canopy-` is canopy's own earlier fit, still running on the service. Anything else is another caller.
- Canopy calls neither `/v1/predict` nor `POST /v1/model/snapshots`, so it sends no `expect_operation_id`. The `operation_id` on `/api/status` is the id to send when it does.

### The service's version is shown

`refresh_model_versions` has two production callers (W1.7):

- `_start_model_version_refresh`, from the lifespan, when `JUNIPER_CANOPY_RECURRENCE_SERVICE_URL` is set. The adapter is built from the same settings `create_backend` uses.
- `api_model_select`, when the recurrence backend is live after the selection. It uses that backend's own adapter, so the version is that of the service the fits go to.

Both run in the background (`asyncio.create_task` over `asyncio.to_thread`), and a refresh in flight is not duplicated. It is `asyncio.to_thread`, not `offload`: this is not a cascor call, and a refresh started by a request has no caller left to decline for. At shutdown the lifespan cancels an unfinished refresh rather than waiting on it (`_stop_model_version_refresh`).

The answer is held in `main._reported_models`. `_model_state_response` reads it and adds `version` to `GET /api/selection` and `POST /api/model/select`, only when a service reported one. The sidebar's Active line shows it, as `Active: Recurrence (LMU) · version 0.5.0`. A lookup that failed reads `version unknown (version lookup failed)`.

Startup is the common case, so a selection response normally carries the version already. A service that was not up at boot, or was restarted or upgraded since, is asked again on the next selection, and the read after that shows the answer.

### Tests

| File | What it pins |
| --- | --- |
| `src/tests/unit/test_recurrence_operation_identity.py` | `TestTheFourRaces` (the plan's four races), `TestNeverSucceededBlindly`, `TestTheBusy409`, `TestTheRequestIsNamed`, `TestTheStatusSaysWhoseOperation` |
| `src/tests/unit/backend/test_recurrence_backend_upstream.py` | the four races as `/api/status` and the status bar show them; following a fit, the three-read tolerance, the window, shutdown, and a connect timeout |
| `src/tests/regression/test_recurrence_version_display.py` | the displayed version comes from the fake service; nothing waits on the lookup; startup and shutdown, and the lifespan's calls |
| `src/tests/fixtures/recurrence_service_fake.py` | the fake service, shaped after juniper-recurrence#192 |

```bash
cd src
pytest tests/unit/test_recurrence_operation_identity.py \
       tests/unit/backend/test_recurrence_backend_upstream.py \
       tests/regression/test_recurrence_version_display.py -q
```

`util/ad-hoc/2026-10-08_w15_w17_mutation_check.py` puts each defect back on a copy of the tree, and requires the tests that name it to fail.

### Pitfalls

- Do not read `state == "trained"`, or `model_present`, as canopy's success. Read `train_outcome`.
- Do not record `failed` on a read timeout. The fit is still running on the service, and the next Start would meet its 409.
- Do not put an exception's text into an outcome's reason. The reason reaches `completion_reason`, which an anonymous caller reads.
- Do not await the version lookup on a request path. It is two blocking HTTP calls to a service that may be down.
- Do not send `version` when nothing was reported. Clients that predate the key must keep seeing the shape they know.

---

## Start-fresh refusal (F1, F2)

Operator runbook for a Start that cascor refuses because the staged dataset is wider than the current network. The behaviour is on `main` as `#681` (Overtoad ruling 2026-09-24). This is not the partial-dataset prompt (`[dataset_shortfall_refused]`), and it is not the X7 status-bar class.

A plain **Start** continues the current network. It cannot add inputs or outputs. `equities` (15 features, 2 outputs) and `mnist` (784 features, 10 outputs) are the two refusals the unit test drives, against the 2-input, 2-output network named in the test's copy of cascor's sentence.

### How canopy recognises it

The literal is `START_FRESH_REQUIRED_MARKER` in `src/frontend/dashboard_manager.py`:

```text
[start_fresh_required]
```

`_is_start_fresh_required_refusal` is a substring test. It runs only when the failed command is `start`. The same marker on Stop, Pause, or any other command stays on the generic alert (`"Stop failed."`, auto-dismiss 8000 ms).

The handler reads `detail_full` when that key is present and non-empty, otherwise `detail`:

| Writer | What lands in the store |
| --- | --- |
| Clientside `reportFailure` | `detail` is the first 300 characters. `detail_full` is the first 4000. The handler prefers `detail_full`. |
| Server-side training-control handler | `detail` only. A structured `error.message` is not cut at 300. The raw-body fallback is 300 characters. |

The marker opens cascor's sentence. Only the HTTP status and two short prefixes come before it (the test's message starts `HTTP 409: Training could not be started: Training cannot be started:` and then the marker), so it sits inside that 300-character prefix and the special alert still opens when only `detail` arrived. The muted shape line is the first sentence after the marker (`split` on `". "`). A truncated `detail` can cut that sentence. The instruction above it does not depend on the cut.

There is **no** fallback sentence. The shortfall marker matches a fixed sentence so an older cascor still opens its prompt. This one does not. A cascor that predates the marker consumed the staged dataset and then refused, so the pending banner was already gone. Pointing the operator at that banner would name a control that is not on screen. Those refusals keep the generic 8-second Start alert.

Renaming the marker on either side drops canopy back to that generic alert. The unit test pins the literal for that reason. cascor's name for the same string is `_PROJECT_API_START_FRESH_REQUIRED_MARKER`.

### What the operator sees

`_start_fresh_required_alert` is a danger alert, dismissable, with **no** `duration`. The generic failure alert auto-dismisses at 8000 ms; this one carries an instruction, so it stays until dismissed or until a later successful command clears every failure alert.

The body reads, in order:

- **"Start refused: the staged dataset is wider than the current network."** (the bold lead).
- "Start continues the current network, and Start cannot widen a network to more features or outputs."
- "To train on this dataset, use **Stop & Restart with new dataset** and turn on **Start fresh**."
- "Nothing was loaded: the dataset is still staged, and the results shown are still the previous run's."
- cascor's first sentence after the marker, in muted text. It names both shapes.

Those two control labels are a contract with the layout. The pending-banner button id is `restart-with-new-dataset-button` and its text is `Stop & Restart with new dataset`, on the banner that reads "Dataset change pending — restart training to apply."
The modal switch id is `restart-start-fresh-toggle` and its label starts with `Start fresh`. The full label is "Start fresh — discard the current model and its retained metrics/history (parameters and snapshots kept)". Renaming either control leaves the alert pointing at nothing.

The partial-data prompt does not open for this refusal. `_open_dataset_shortfall_prompt_handler` returns `no_update` for all three outputs.

### Restart modal (F2)

The switch defaults to **off** (`value=False`), and the modal resets it to off every time it opens.

| Toggle | What happens |
| --- | --- |
| Off | Continue the current model. Retained metrics and history stay, for cross-dataset continuity. |
| On | Discard the current model and its retained metrics and history. Rebuild a vanilla, untrained network from the dataset. Applied parameters carry over, including edits in the modal. On-disk snapshots are kept. |

The label and both help texts say the **applied parameters carry over**, including edits made below, and that on-disk snapshots are kept. That replaced "functionally a clean stack launch". A clean launch would reset parameters to the engine defaults. The modal must not contain that phrase.

That carry-over sentence is the service-mode contract: cascor keeps the parameters already applied when it rebuilds (recorded as juniper-cascor#685). A cascor that still resets a start-fresh to engine defaults drops those edits, and the modal text is then wrong.

Demo mode has no `start_fresh` body field. `DemoBackend.start_training` calls `DemoMode.start(reset=bool(reset or start_fresh))`, and a reset clears the epoch and the metrics history. The restart route always passes `reset: true` (the modal sends it, and it is the body default), so a demo restart resets the run whichever way the toggle is set. Do not read the modal sentence as a guarantee about the demo engine.

### Confirm order

`_execute_restart_handler` does three steps, and it stops at the first failure:

1. If the dataset type, or a dataset field the modal renders for that type, differs from the baseline captured when the modal opened, re-stage with `POST /api/stage_dataset`. A staging failure aborts. The pending banner stays open. The `enabled[0]` swap of a stranded dataset counts as a difference: the baseline keeps the sidebar's value, so Confirm re-stages the swapped dataset the modal displays (juniper-canopy#735).
2. If a parameter field differs, clamp and apply through `/api/set_params` **before** the restart. An apply failure aborts. A re-stage that already succeeded is left in place.
3. `POST /api/train/restart` with `{"start_fresh": <toggle>, "reset": true}`.

An untouched Confirm skips steps 1 and 2, unless the modal swapped a stranded dataset when it opened. It does not send `nn_model`. When a re-stage or a parameter apply does run, the body includes the tab's `nn_model` (omitted when no model is selected). Those routes answer 409 when that mirror is not the server's selection, and the restart does not start.

The re-stage payload is the dataset type, the typed fields the modal renders for that type, and that type's registry seed (`dataset_default_params`).
Which typed fields render is `recurrence_request.staged_typed_fields`: all four for spiral, Samples alone for `mnist`, which declares `n_samples` and not `noise` (juniper-canopy#778), Samples and Noise for the other rank-2 types, and none for `equities` or a sequence generator, none of which declares `n_samples` or `noise` (juniper-canopy#735).
A field the type does not render is never re-staged.
The Restart plan is built from the same payload. It names everything a re-stage sends, the registry defaults and the model mirror included, and every value it does not send.
So Confirm re-stages exactly what the modal displays, which is the Overtoad's 2026-09-22 ruling (§5.6.1 point 4 of juniper-ml's `JUNIPER_2026-06-17_JUNIPER-CANOPY_MODEL-DATASET-SELECTION-DESIGN.md`).
The modal does not render schema-driven generator params, so a custom list applied earlier from the sidebar is not carried. Re-staging `equities` sends the seed's symbols; it does not send a sidebar override.
An empty dataset type is refused locally (`"No dataset selected — nothing to re-stage."`) and is not posted as `{}`.

On the cascor service path, `ServiceBackend` shapes every staging body before cascor sees it: Apply, the live swap and this re-stage alike (`recurrence_request.shape_stage_payload`, juniper-canopy#736).
A generator with a `dataset_schema.DECLARED_PARAM_DEFAULTS` entry (today flat `equities` and `mnist`, juniper-canopy#778) is forwarded as its registry seed plus the fields the operator edited, with nothing it does not declare. Every other generator's body is forwarded as staged.

`/api/train/restart` (`main.py`) then:

- If the recorded selection is not the backend that is running (`_selection_inactive_reason`), returns 409 **before** stopping the current run.
- If a run is active: stop, then wait until it has stopped. The wait timeout is 504 with `retriable: true`. The staged dataset stays, and the outcome says to retry.
- Idle, completed, and failed runs skip the stop and go straight to start.
- Start calls `backend.start_training(reset=..., start_fresh=...)`.

On the service path, `start_fresh=true` is a separate POST body, `{"start_fresh": true}`, to cascor `POST /v1/training/start`. The parameters are **not** in that body; they were applied in step 2. The legacy `reset` flag is not forwarded.
The cascor-client public `start_training()` cannot carry `start_fresh`. That is still true of 0.8.0, the version canopy pins (`>=0.8.0,<0.9.0`). So the adapter posts through the client's own transport (`CascorServiceAdapter.start_training_background`). Collapse that reach-in only when the client's public method grows the field.

Success closes the modal and the pending banner. The outcome reads "a fresh model" when the toggle was on, and "continued the current model" when it was off. When a bounded status peek finds the new run already completed or failed (`instant_complete`), the outcome adds the instant-convergence sentence ("converged immediately (epoch 0)"). That peek must not turn a successful restart into a failure. A failed restart leaves the banner open (`no_update`).

### Tests

`src/tests/unit/frontend/test_start_fresh_refusal_and_modal_text.py` (unit).

| What it pins | Why |
| --- | --- |
| Marker literal `[start_fresh_required]` | A rename on one side silently selects the generic alert |
| Equities and mnist refusals name both controls, say the dataset is still staged, and quote cascor's shape sentence | The instruction has to match the refusal the operator can see |
| A 300-character `detail` alone still opens this alert | The REST path may carry only `detail` |
| `duration` is unset; a Start failure without the marker keeps `duration == 8000` | An instruction is not an 8-second toast |
| The marker on a non-start command is not this alert | Recognition is command-scoped |
| The shortfall prompt stays closed | A width refusal is not a partial-dataset refusal |
| Banner button text and toggle label prefix | The alert names controls that exist |
| "parameters and snapshots kept", "The applied parameters carry over", and the absence of "clean stack launch" | F2 wording |

```bash
cd src && pytest tests/unit/frontend/test_start_fresh_refusal_and_modal_text.py -v
```

### Constraints

- Do not add a fallback sentence for a cascor that lacks the marker. The banner it would name is already gone.
- Leave `duration` unset. The alert is an instruction.
- Keep the two control labels in lockstep with the alert. The tests fail if either label changes.
- Do not match this refusal with the shortfall sentence. An outage must not open a prompt that re-sends the request, and a width refusal must not open that prompt either.
- Do not put the learning rate in the `start_fresh` body. Apply parameters first; the start body is only the flag.
- Do not describe Start fresh as a clean stack launch. That sentence is what F2 removed.
- Do not assume a modal re-stage repeats a sidebar generator override. It sends the registry seed for the dataset type.

## Further Reading

- [`AGENTS.md`](../AGENTS.md) — the resident agent guide this material was relocated from.
- [`docs/REFERENCE.md`](REFERENCE.md) — index of technical reference documents.
- [`docs/DOCUMENTATION_OVERVIEW.md`](DOCUMENTATION_OVERVIEW.md) — documentation navigation, and the
  authoring/maintenance rules relocated in the preceding cut.
