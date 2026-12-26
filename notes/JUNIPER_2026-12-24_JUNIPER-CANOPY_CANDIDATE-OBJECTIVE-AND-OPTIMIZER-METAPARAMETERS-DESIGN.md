# Candidate objective and candidate optimizer in the dashboard: design

**Project**: Juniper
**Sub-Project**: juniper-canopy
**Author**: Paul Calnon
**License**: MIT License
**Version**: 0.2.0
**Date**: 2026-12-24
**Status**: Design. The two selectors depend on juniper-cascor exposing them (the cascor design, phase 2), and the choices in §6 are recommendations and are the Overtoad's to rule. A third selector, `candidate_weight_selection`, was directed on 2026-12-26 and is built (§10); its decision C5 is provisional.
**Related**: `juniper-cascor/notes/JUNIPER_2026-12-24_JUNIPER-CASCOR_CANDIDATE-OBJECTIVE-AND-OPTIMIZER-METAPARAMETERS-DESIGN.md` ("the cascor design": the selectors, their values and their path through the service); `juniper-cambium/notes/JUNIPER_2026-12-23_JUNIPER-CAMBIUM_SUB-PROJECT-PLAN-AND-STATUS.md` (the sub-project that tracks this work)

---

juniper-cascor is gaining two categorical metaparameters for candidate training: `candidate_objective` and `candidate_optimizer_type`. The Overtoad directed on 2026-12-24 that the dashboard display them and let them be changed, and that they be exposed in the API. This note says how canopy does that, by following the path its one comparable control already takes.

canopy has such a control: the output layer's optimizer. It is a dropdown whose choice travels to cascor and back, so the design is mostly "do what `nn_optimizer_type` does, for two candidate settings". The exceptions are worth more attention than the rule: demo mode ignores the existing categorical settings, the read-only Parameters tab does not show them, and the dashboard's "correlation" displays need a second number when the objective is not the correlation.

## 1. What the two settings are

From the cascor design, §3. The defaults are today's behavior.

| cascor name | Values in the first release | Default | Meaning |
|---|---|---|---|
| `candidate_objective` | `correlation`, `covariance` | `correlation` | What a candidate maximizes: the normalized Pearson correlation with the residual error, or the covariance of Fahlman and Lebiere's paper |
| `candidate_optimizer_type` | `gradient_ascent`, `quickprop` | `gradient_ascent` | How a candidate's weights are moved: a plain gradient step, or the paper's quickprop |

More values may follow (the cascor design, §6). Nothing here depends on how many there are.

## 2. The precedent: `nn_optimizer_type`

Read at juniper-canopy `c3e3c2e3`. Between that commit and `origin/main` `4aef12e7` the only cited file that changed is `src/canopy_constants.py` (two lines).

| Step | Where |
|---|---|
| The allowed values and the default | `TrainingConstants.OPTIMIZER_TYPE_OPTIONS` and `DEFAULT_OPTIMIZER_TYPE` in `src/canopy_constants.py`, a hand-kept mirror of cascor's `Literal` |
| The control | `dcc.Dropdown(id="nn-optimizer-type-dropdown")` in the sidebar's Meta Parameters card, `src/frontend/dashboard_manager.py` |
| Noticing an edit | `track_param_changes` and `_track_param_changes_handler` |
| Applying it | `apply_parameters`, `_apply_parameters_handler`, `_apply_params_via_backend`, which posts to canopy's own `/api/set_params` |
| canopy's route | `api_set_params` and `SetParamsRequest` in `src/main.py`, with the allow-lists `nn_keys` and `cn_keys` |
| To cascor | `CascorServiceAdapter.apply_params` in `src/backend/cascor_service_adapter.py`: the name map (`nn_optimizer_type` to `optimizer_type`), the hot and cold sets, then `JuniperCascorClient.update_params`, a `PATCH /training/params` |
| Reading it back | `init_params_from_backend` reads `/api/state`, which in service mode is filled from `get_training_params()` through the reverse map |

## 3. The design

### 3.1 Names and placement

| canopy key | cascor key | Control | Label |
|---|---|---|---|
| `cn_objective` | `candidate_objective` | `cn-objective-dropdown` | Candidate Objective |
| `cn_optimizer_type` | `candidate_optimizer_type` | `cn-optimizer-type-dropdown` | Candidate Optimizer |

Both go in the Candidate Nodes subsection of the Meta Parameters card, beside the pool and training controls. They are dropdowns, as the output optimizer is: the list of values is expected to grow, and a radio group does not scale past three or four.

### 3.2 What changes, file by file

| File | Change |
|---|---|
| `src/canopy_constants.py` | `CANDIDATE_OBJECTIVE_OPTIONS`, `DEFAULT_CANDIDATE_OBJECTIVE`, `CANDIDATE_OPTIMIZER_TYPE_OPTIONS`, `DEFAULT_CANDIDATE_OPTIMIZER_TYPE`, mirroring cascor |
| `src/frontend/dashboard_manager.py` | Two dropdowns; each added to the three callback lists (track, apply, initialize) and their handlers |
| `src/frontend/tooltips.py` | One entry each, saying what the choice does and that it applies from the next candidate phase |
| `src/main.py` | Two fields on `SetParamsRequest`; both keys in `cn_keys`; both in the demo branch of `/api/state` |
| `src/backend/cascor_service_adapter.py` | Two entries in the name map and its reverse; both keys in the cold set |
| `src/demo_mode.py` | `cn_param_map` entries, and the behavior of §4 |
| `src/frontend/components/parameters_panel.py` | Two rows in the candidate table, with `"—"` for the range as the other categorical row has |
| Tests | Below |

`SetParamsRequest` drops a field it does not declare without any error, a trap its own comment records, so the two fields are part of the minimum change and not a follow-up.

### 3.3 Cold, not hot

Both keys go in the cold set: they travel by REST and take effect at the next candidate-training phase, never inside one, because the candidates of one pool must be trained on the same objective to be compared (the cascor design, §7). The tooltip says so. This is how the output optimizer is handled, for the matching reason.

### 3.4 The correlation displays

canopy shows a candidate's "correlation" in several places, and `cn_correlation_threshold` is a number between 0 and 1. Under `covariance` the quantity a candidate maximizes is not on that scale.

cascor will keep reporting the Pearson correlation for every candidate, and will add `objective_value`, the quantity that was maximized (the cascor design, §4.3). So:

- every existing correlation display and the threshold control keep their meaning and need no change;
- where a candidate's score is shown, the objective's value is shown beside it when the objective is not `correlation`, labelled with the objective's name.

### 3.5 Allowed values

canopy holds the lists by hand, as it does for the output optimizer, and a test compares them with cascor's. If cascor later reports its allowed values through the API (the cascor design, M8), canopy reads them instead and the mirror goes away. canopy does not validate the value itself: cascor's schema is the authority and its refusal is shown to the user, as now.

## 4. Demo mode

Demo mode is where the existing pattern is weakest, and where this design asks for more than a copy.

- `DemoMode.apply_params` maps neither `nn_optimizer_type` nor `nn_activation_function_name`, so in demo mode those two settings come back as skipped and the dropdowns do nothing.
- The demo trains its candidates with `torch.optim.Adam`, which is not cascor's plain gradient step. `notes/development/ROOT_CAUSE_CANDIDATE_QUALITY_DEGRADATION.md` already records that difference.

A selector that is displayed, accepts a choice and changes nothing would mislead on a research dashboard. Recommended (§6, C2): demo mode implements both objectives and both optimizers on its own small candidate, and its default becomes the plain gradient step, so that demo and service mode mean the same thing by the same setting. Until that is built, the two dropdowns are disabled in demo mode with a tooltip that says why.

The demo's present use of Adam for candidates would then be a visible, selectable value once cascor offers `adam` (the cascor design, §6), instead of an undeclared difference.

## 5. canopy's own API

- `POST /api/set_params` accepts `cn_objective` and `cn_optimizer_type`.
- `GET /api/state` returns both in both modes.
- The `/ws/control` command `set_params` reaches the same `apply_params` and needs no change of its own; the `params_updated` broadcast carries the new keys.
- `docs/api/API_REFERENCE.md` documents `GET /api/state` and the WebSocket command and does not document `POST /api/set_params` at all. The implementation adds the route to it.

## 6. Decisions for the Overtoad

| ID | Question | Recommendation |
|---|---|---|
| C1 | Names and placement | The keys, controls and labels of §3.1, in the Candidate Nodes subsection |
| C2 | Demo mode | Implement both selectors in the demo and make its default the plain gradient step; disable the controls there until that is done (§4) |
| C3 | The read-only Parameters tab | Add the two rows. The output optimizer, the activation function, the output epochs and the output-weight initialization are missing from that tab today; adding them is a separate, small item. |
| C4 | Showing the objective's value | Beside the correlation wherever a candidate's score appears, only when the objective is not `correlation` (§3.4) |

## 7. Tests the change owes

- `src/tests/contract/test_param_map_completeness.py` already fails when an apply input has no map entry; both new inputs are covered by it.
- The constants mirror: a test that the two option lists equal cascor's, of the kind `src/tests/unit/test_cascor_patch_bounds.py` is for the numeric bounds.
- The round trip in service mode against a fake cascor: choose a value, apply, and read the same value back from `/api/state`.
- Demo mode: the value is applied, not skipped, and a candidate trained under each value differs as expected; or, before §4 is built, the controls are disabled.
- A user-interface test that the two dropdowns exist, start at the backend's values and mark the form as changed when edited.

## 8. Documents the implementation updates

`docs/api/API_REFERENCE.md` and `docs/api/API_SCHEMAS.md`, `docs/AGENTS_REFERENCE.md` (the route table), `docs/USER_MANUAL.md` (Configuration Parameters, the Parameters tab), `docs/demo/DEMO_MODE_REFERENCE.md` and `DEMO_MODE_MANUAL.md`, `docs/cascor/CONSTANTS_GUIDE.md`, `notes/UI_STANDARDS.md` if a new control style is introduced (none is planned), and `CHANGELOG.md`.

## 9. Status and tracking

| Item | State |
|---|---|
| This design | First issue, 2026-12-24 |
| Dependency | juniper-cascor phase 2 (the selectors in its REST models), not started |
| Implementation | Not started for the two selectors; `cn_weight_selection` (§10) is built |

`notes/development/JUNIPER-CANOPY_POST-RELEASE_DEVELOPMENT-ROADMAP.md` is marked superseded and is not extended. Status is kept here and in the Cambium plan named above.

## 10. A third selector: which weights a trained candidate keeps

The Overtoad directed on 2026-12-26 that juniper-cascor gain a third candidate selector, `candidate_weight_selection`, exposed in its API and shown and editable here. The cascor design's §11 defines it: `"last"` returns a candidate's weights as training left them (cascor's behavior before juniper-cascor#836), `"best"` returns the weights of the epoch at which its correlation was highest and is cascor's default (the Overtoad's ruling of 2026-12-26), and either way the reported correlation is that of the returned weights. It is built ahead of the two selectors above, along the same path. Nothing here rules C1 to C4.

### 10.1 Placement and path

| canopy key | cascor key | Control | Label | Values shown |
|---|---|---|---|---|
| `cn_weight_selection` | `candidate_weight_selection` | `cn-weight-selection-dropdown` | Candidate Weights Kept | `last` as "Last epoch", `best` as "Best epoch" |

It follows §3.2's file list: a constant pair in `src/canopy_constants.py`, a dropdown in the Candidate Nodes subsection added to the track, apply and initialize callbacks, a field on `SetParamsRequest` and the key in `cn_keys`, a name-map entry in the service adapter with the key in the cold set (§3.3), the demo branch of `/api/state`, a tooltip, and a row in the read-only Parameters tab. canopy does not validate the value: cascor's schema refuses anything else.

### 10.2 Demo mode honors it

Unlike the two selectors of §4, this one costs the demo almost nothing, and the demo already takes a side. `DemoMode._train_candidate` keeps the weights of a candidate's best step, so the demo has always behaved as `"best"`. It also paired each correlation with the weights after that step's update rather than the weights it measured, so the correlation it reported was not quite that of the weights it kept.

So, provisionally (C5 below):

- the demo implements both values. `"best"` keeps the weights it measured at the best step, so the reported correlation is theirs; `"last"` keeps the final weights and reports their correlation, measured once more after the loop.
- the demo's own default stays `"best"`, its present behavior, which matches cascor's default. `/api/state` reports the value in force in each mode, so the dropdown shows `Best epoch` in demo mode and cascor's value in service mode: `Best epoch` unless changed, or `Last epoch` against a cascor older than juniper-cascor#836, which has no such key and always keeps the last weights. Against such a cascor, canopy drops the key from an apply and reports it as skipped, because cascor's request models forbid unknown keys and would refuse the whole form.

### 10.3 Decisions, provisional

| ID | Decision |
|---|---|
| C5 | The key, control and label of §10.1; demo mode honors the selector with its own default `"best"` (§10.2) |

### 10.4 Tests

Those of §7 for one key: the parameter-map completeness test covers the new input; the option list equals cascor's; the service-mode round trip; the demo applies the value instead of skipping it, and `"last"` and `"best"` keep the weights each names; the dropdown exists and starts at the backend's value.

## 11. Record of changes

| Date | Version | Change |
|---|---|---|
| 2026-12-24 | 0.1.0 | First issue. |
| 2026-12-26 | 0.2.0 | §10: the third selector, `candidate_weight_selection`, shown and edited as `cn_weight_selection`; provisional decision C5. The record of changes is now §11. |
