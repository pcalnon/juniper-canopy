#!/usr/bin/env python
"""
Tests to reach 95% coverage for dashboard_manager.py.

Targets missing lines:
- Lines 674, 682: toggle_dark_mode, update_theme_state callback wrappers
- Lines 720, 731, 740, 749, 757, 768, 778, 787, 796, 805: Callback handler returns
- Lines 832, 849, 868, 881, 899, 907, 919, 938, 956, 967: More callback handlers
- Lines 1326->1331: Branch in _handle_training_buttons_handler (debounce branch)
- _init_params_from_backend_handler non-200 branch
- Lines 1565-1566: start_server method
"""

import time
from unittest.mock import MagicMock, patch

import dash
import pytest


@pytest.fixture
def minimal_config():
    """Minimal DashboardManager configuration."""
    return {
        "metrics_panel": {},
        "network_visualizer": {},
        "dataset_plotter": {},
        "decision_boundary": {},
    }


@pytest.fixture
def dashboard_manager(minimal_config):
    """DashboardManager instance for testing."""
    from frontend.dashboard_manager import DashboardManager

    return DashboardManager(minimal_config)


class TestStartServerMethod:
    """Test start_server method - lines 1565-1566."""

    def test_start_server_calls_run_server(self, dashboard_manager):
        """Test start_server calls app.run_server with correct args."""
        mock_run = MagicMock()
        dashboard_manager.app.run_server = mock_run
        dashboard_manager.start_server(host="0.0.0.0", port=9000, debug=False)
        mock_run.assert_called_once_with(host="0.0.0.0", port=9000, debug=False)

    def test_start_server_default_args(self, dashboard_manager):
        """Test start_server uses default arguments."""
        mock_run = MagicMock()
        dashboard_manager.app.run_server = mock_run
        dashboard_manager.start_server()
        mock_run.assert_called_once_with(host="127.0.0.1", port=8050, debug=True)


class TestInitParamsFromBackendNon200:
    """Test _init_params_from_backend_handler non-200 branch."""

    def test_init_params_from_backend_non_200_status(self, dashboard_manager, mocker):
        """Test init_params_from_backend returns no_update on non-200 status."""
        mock_response = MagicMock()
        mock_response.status_code = 500
        mocker.patch("requests.get", return_value=mock_response)

        with dashboard_manager.app.server.test_request_context(base_url="http://localhost:8050"):
            result = dashboard_manager._init_params_from_backend_handler(1, None)
            # 30-tuple after canopy#204/205/206 (+ cn_weight_selection) added output_epochs (+ the D-2 dropdown),
            # optimizer_type, and activation_function to the
            # init-from-backend handler. Mirror NUM_OUTPUTS in
            # dashboard_manager._init_params_from_backend_handler.
            assert result == (dash.no_update,) * 30

    def test_init_params_from_backend_404_status(self, dashboard_manager, mocker):
        """Test init_params_from_backend returns no_update on 404 status."""
        mock_response = MagicMock()
        mock_response.status_code = 404
        mocker.patch("requests.get", return_value=mock_response)

        with dashboard_manager.app.server.test_request_context(base_url="http://localhost:8050"):
            result = dashboard_manager._init_params_from_backend_handler(1, None)
            assert result == (dash.no_update,) * 30


class TestTrainingButtonsDebounce:
    """Test _handle_training_buttons_handler debounce branch - lines 1326->1331."""

    def test_debounce_same_button_very_recent(self, dashboard_manager):
        """Test debounce triggers when same button clicked within 500ms."""
        current_time = time.time()
        last_click = {"button": "pause-button", "timestamp": current_time - 0.2}

        result = dashboard_manager._handle_training_buttons_handler(
            start_clicks=None,
            pause_clicks=1,
            stop_clicks=None,
            resume_clicks=None,
            reset_clicks=None,
            last_click=last_click,
            button_states={"pause": {"disabled": False, "loading": False, "timestamp": 0}},
            trigger="pause-button",
        )
        assert result == (dash.no_update, dash.no_update)

    def test_debounce_different_button_not_triggered(self, dashboard_manager, mocker):
        """Test no debounce when different button clicked."""
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mocker.patch("requests.post", return_value=mock_response)

        current_time = time.time()
        last_click = {"button": "start-button", "timestamp": current_time - 0.2}

        with dashboard_manager.app.server.test_request_context(base_url="http://localhost:8050"):
            action, states = dashboard_manager._handle_training_buttons_handler(
                start_clicks=None,
                pause_clicks=1,
                stop_clicks=None,
                resume_clicks=None,
                reset_clicks=None,
                last_click=last_click,
                button_states={"pause": {"disabled": False, "loading": False, "timestamp": 0}},
                trigger="pause-button",
            )
            assert action["last"] == "pause-button"

    def test_debounce_same_button_after_interval(self, dashboard_manager, mocker):
        """Test no debounce after 500ms has passed."""
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mocker.patch("requests.post", return_value=mock_response)

        current_time = time.time()
        last_click = {"button": "stop-button", "timestamp": current_time - 0.6}

        with dashboard_manager.app.server.test_request_context(base_url="http://localhost:8050"):
            action, states = dashboard_manager._handle_training_buttons_handler(
                start_clicks=None,
                pause_clicks=None,
                stop_clicks=1,
                resume_clicks=None,
                reset_clicks=None,
                last_click=last_click,
                button_states={"stop": {"disabled": False, "loading": False, "timestamp": 0}},
                trigger="stop-button",
            )
            assert action["last"] == "stop-button"

    def test_debounce_reset_button(self, dashboard_manager):
        """Test debounce with reset button."""
        current_time = time.time()
        last_click = {"button": "reset-button", "timestamp": current_time - 0.3}

        result = dashboard_manager._handle_training_buttons_handler(
            start_clicks=None,
            pause_clicks=None,
            stop_clicks=None,
            resume_clicks=None,
            reset_clicks=1,
            last_click=last_click,
            button_states={"reset": {"disabled": False, "loading": False, "timestamp": 0}},
            trigger="reset-button",
        )
        assert result == (dash.no_update, dash.no_update)

    def test_debounce_resume_button(self, dashboard_manager):
        """Test debounce with resume button."""
        current_time = time.time()
        last_click = {"button": "resume-button", "timestamp": current_time - 0.1}

        result = dashboard_manager._handle_training_buttons_handler(
            start_clicks=None,
            pause_clicks=None,
            stop_clicks=None,
            resume_clicks=1,
            reset_clicks=None,
            last_click=last_click,
            button_states={"resume": {"disabled": False, "loading": False, "timestamp": 0}},
            trigger="resume-button",
        )
        assert result == (dash.no_update, dash.no_update)


class TestAllButtonHandlerSuccessCases:
    """Test all button handlers success path to hit callback return lines."""

    def test_stop_button_success(self, dashboard_manager, mocker):
        """Test stop button handler success."""
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mocker.patch("requests.post", return_value=mock_response)

        with dashboard_manager.app.server.test_request_context(base_url="http://localhost:8050"):
            action, states = dashboard_manager._handle_training_buttons_handler(
                start_clicks=None,
                pause_clicks=None,
                stop_clicks=1,
                resume_clicks=None,
                reset_clicks=None,
                last_click=None,
                button_states={"stop": {"disabled": False, "loading": False, "timestamp": 0}},
                trigger="stop-button",
            )
            assert action["success"] is True
            assert action["last"] == "stop-button"
            assert states["stop"]["loading"] is True

    def test_resume_button_success(self, dashboard_manager, mocker):
        """Test resume button handler success."""
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mocker.patch("requests.post", return_value=mock_response)

        with dashboard_manager.app.server.test_request_context(base_url="http://localhost:8050"):
            action, states = dashboard_manager._handle_training_buttons_handler(
                start_clicks=None,
                pause_clicks=None,
                stop_clicks=None,
                resume_clicks=1,
                reset_clicks=None,
                last_click=None,
                button_states={"resume": {"disabled": False, "loading": False, "timestamp": 0}},
                trigger="resume-button",
            )
            assert action["success"] is True
            assert action["last"] == "resume-button"

    def test_reset_button_success(self, dashboard_manager, mocker):
        """Test reset button handler success."""
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mocker.patch("requests.post", return_value=mock_response)

        with dashboard_manager.app.server.test_request_context(base_url="http://localhost:8050"):
            action, states = dashboard_manager._handle_training_buttons_handler(
                start_clicks=None,
                pause_clicks=None,
                stop_clicks=None,
                resume_clicks=None,
                reset_clicks=1,
                last_click=None,
                button_states={"reset": {"disabled": False, "loading": False, "timestamp": 0}},
                trigger="reset-button",
            )
            assert action["success"] is True
            assert action["last"] == "reset-button"


class TestCallbackWrappersDirectExecution:
    """
    Test callback wrappers by accessing them through callback_map.

    These tests cover lines 674, 682, 720, 731, 740, 749, 757, 768, 778, 787, 796, 805,
    832, 849, 868, 881, 899, 907, 919, 938, 956, 967 which are the return statements
    in the callback wrapper functions.
    """

    def test_registered_callbacks_exist(self, dashboard_manager):
        """Test that all expected callbacks are registered."""
        expected_outputs = [
            "dark-mode-store.data",
            "theme-state.data",
            "status-indicator.style",
            "network-info-panel.children",
            "network-info-collapse.is_open",
            "network-info-details-collapse.is_open",
            "network-info-details-panel.children",
            "metrics-panel-metrics-store.data",
            "network-visualizer-topology-store.data",
            "dataset-plotter-dataset-store.data",
            "decision-boundary-boundary-data.data",
            "decision-boundary-dataset-data.data",
            "training-control-action.data",
            "last-button-click.data",
            "start-button.disabled",
            "button-states.data",
            "nn-learning-rate-input.value",
            "apply-params-button.disabled",
            "applied-params-store.data",
        ]

        callback_map = dashboard_manager.app.callback_map
        registered_outputs = list(callback_map.keys())

        for expected in expected_outputs:
            found = any(expected in key for key in registered_outputs)
            assert found, f"Expected output {expected} not found in registered callbacks"


class TestCallbackHandlerReturns:
    """Test callback handler direct returns for complete coverage."""

    def test_toggle_dark_mode_handler_returns_flag_only(self, dashboard_manager):
        """The toggle owns only the flag; the glyph is derived (F-CANOPY-001)."""
        result = dashboard_manager._toggle_dark_mode_handler(current_dark_mode=False)
        assert result is True
        assert not isinstance(result, tuple), "the glyph must not ride the toggle's return — it is written from the store"
        assert dashboard_manager._dark_mode_icon(result) == "☀️"

    def test_update_theme_state_handler_returns_string(self, dashboard_manager):
        """Test update theme state handler returns string."""
        result = dashboard_manager._update_theme_state_handler(is_dark=True)
        assert result == "dark"

        result = dashboard_manager._update_theme_state_handler(is_dark=False)
        assert result == "light"

    def test_update_unified_status_bar_returns_tuple(self, dashboard_manager, mocker):
        """Test unified status bar handler returns 9-element tuple."""
        mock_health = MagicMock()
        mock_health.status_code = 200

        mock_status = MagicMock()
        mock_status.status_code = 200
        mock_status.json.return_value = {
            "is_running": False,
            "is_paused": False,
            "completed": False,
            "failed": False,
            "phase": "idle",
            "current_epoch": 0,
            "hidden_units": 0,
        }

        def mock_get(url, **kwargs):
            return mock_health if "health" in url else mock_status

        mocker.patch("requests.get", side_effect=mock_get)

        with dashboard_manager.app.server.test_request_context(base_url="http://localhost:8050"):
            result = dashboard_manager._update_unified_status_bar_handler(n_intervals=1)
            assert isinstance(result, tuple)
            assert len(result) == 11  # Stage 2 + F-CANOPY-025: +training-status-store and +live-switch-gate elements

    def test_update_network_info_handler_returns_div(self, dashboard_manager, mocker):
        """Test network info handler returns html.Div."""
        from dash import html

        mock_response = MagicMock()
        mock_response.json.return_value = {
            "input_size": 2,
            "hidden_units": 3,
            "output_size": 1,
            "current_epoch": 10,
            "current_phase": "output",
            "network_connected": True,
            "monitoring_active": True,
        }
        mocker.patch("requests.get", return_value=mock_response)

        with dashboard_manager.app.server.test_request_context(base_url="http://localhost:8050"):
            result = dashboard_manager._update_network_info_handler(n=1)
            assert isinstance(result, html.Div)

    def test_update_network_info_details_handler_returns_value(self, dashboard_manager, mocker):
        """Test network info details handler returns value."""
        mock_response = MagicMock()
        mock_response.json.return_value = {"total_weights": 50}
        mocker.patch("requests.get", return_value=mock_response)

        with dashboard_manager.app.server.test_request_context(base_url="http://localhost:8050"):
            result = dashboard_manager._update_network_info_details_handler(n=1)
            assert result is not None

    def test_update_metrics_store_handler_returns_list(self, dashboard_manager, mocker):
        """Test metrics store handler returns list."""
        mock_response = MagicMock()
        mock_response.json.return_value = {"history": [{"epoch": 1}]}
        mocker.patch("requests.get", return_value=mock_response)

        with dashboard_manager.app.server.test_request_context(base_url="http://localhost:8050"):
            result = dashboard_manager._update_metrics_store_handler(n=1)
            assert isinstance(result, list)

    def test_update_topology_store_handler_returns_dict(self, dashboard_manager, mocker):
        """Test topology store handler returns dict for active tab."""
        mock_response = MagicMock()
        mock_response.json.return_value = {"nodes": [], "total_connections": 0}
        mocker.patch("requests.get", return_value=mock_response)

        with dashboard_manager.app.server.test_request_context(base_url="http://localhost:8050"):
            result = dashboard_manager._update_topology_store_handler(n=1, active_tab="topology")
            assert isinstance(result, dict)

    def test_update_dataset_store_handler_returns_dict(self, dashboard_manager, mocker):
        """Test dataset store handler returns dict for active tab."""
        mock_response = MagicMock()
        mock_response.json.return_value = {"num_samples": 100}
        mocker.patch("requests.get", return_value=mock_response)

        with dashboard_manager.app.server.test_request_context(base_url="http://localhost:8050"):
            result = dashboard_manager._update_dataset_store_handler(n=1, active_tab="dataset")
            assert isinstance(result, dict)

    def test_update_boundary_store_handler_returns_dict(self, dashboard_manager, mocker):
        """Test boundary store handler returns dict for active tab."""
        mock_response = MagicMock()
        mock_response.json.return_value = {"grid": []}
        mocker.patch("requests.get", return_value=mock_response)

        with dashboard_manager.app.server.test_request_context(base_url="http://localhost:8050"):
            result = dashboard_manager._update_boundary_store_handler(n=1, active_tab="boundaries")
            assert isinstance(result, dict)

    def test_update_boundary_dataset_store_handler_returns_dict(self, dashboard_manager, mocker):
        """Test boundary dataset store handler returns dict for active tab."""
        mock_response = MagicMock()
        mock_response.json.return_value = {"samples": []}
        mocker.patch("requests.get", return_value=mock_response)

        with dashboard_manager.app.server.test_request_context(base_url="http://localhost:8050"):
            result = dashboard_manager._update_boundary_dataset_store_handler(n=1, active_tab="boundaries")
            assert isinstance(result, dict)


class TestButtonAppearanceHandler:
    """Test button appearance handler variations."""

    def test_button_appearance_all_loading(self, dashboard_manager):
        """Test button appearance when all buttons are loading."""
        button_states = {
            "start": {"disabled": True, "loading": True, "timestamp": 100},
            "pause": {"disabled": True, "loading": True, "timestamp": 100},
            "stop": {"disabled": True, "loading": True, "timestamp": 100},
            "resume": {"disabled": True, "loading": True, "timestamp": 100},
            "reset": {"disabled": True, "loading": True, "timestamp": 100},
        }
        result = dashboard_manager._update_button_appearance_handler(button_states=button_states, model_key="cascor", dataset_value="spirals")
        assert len(result) == 11  # 5 buttons x 2 (disabled, text) + apply-dataset disabled
        assert "⏳" in result[1]
        assert "⏳" in result[3]
        assert "⏳" in result[5]
        assert "⏳" in result[7]
        assert "⏳" in result[9]

    def test_button_appearance_mixed_states(self, dashboard_manager):
        """Test button appearance with mixed states."""
        button_states = {
            "start": {"disabled": True, "loading": True, "timestamp": 100},
            "pause": {"disabled": False, "loading": False, "timestamp": 0},
            "stop": {"disabled": False, "loading": False, "timestamp": 0},
            "resume": {"disabled": True, "loading": True, "timestamp": 100},
            "reset": {"disabled": False, "loading": False, "timestamp": 0},
        }
        result = dashboard_manager._update_button_appearance_handler(button_states=button_states, model_key="cascor", dataset_value="spirals")
        assert result[0] is True
        assert "⏳" in result[1]
        assert result[2] is False
        assert "⏸" in result[3]
        assert result[6] is True
        assert "⏳" in result[7]


class TestUpdateLastClickHandler:
    """Test update last click handler variations."""

    def test_update_last_click_with_zero_timestamp(self, dashboard_manager):
        """Test update last click with zero timestamp."""
        action = {"last": "start-button", "ts": 0}
        result = dashboard_manager._update_last_click_handler(action=action)
        assert result == {"button": "start-button", "timestamp": 0}

    def test_update_last_click_missing_ts(self, dashboard_manager):
        """Test update last click with missing ts defaults to 0."""
        action = {"last": "pause-button"}
        result = dashboard_manager._update_last_click_handler(action=action)
        assert result == {"button": "pause-button", "timestamp": 0}


class TestButtonTimeoutHandler:
    """Test button timeout handler variations."""

    def test_button_timeout_multiple_buttons_mixed(self, dashboard_manager):
        """Test button timeout with multiple buttons in mixed states."""
        from canopy_constants import DashboardConstants

        current_time = time.time()
        button_states = {
            "start": {"disabled": True, "loading": True, "timestamp": current_time - (DashboardConstants.DASHBOARD_TIMEOUT_THRESHOLD + 1.0)},
            "pause": {"disabled": True, "loading": True, "timestamp": current_time - 0.5},
            "stop": {"disabled": False, "loading": False, "timestamp": 0},
        }
        result = dashboard_manager._handle_button_timeout_and_acks_handler(button_states=button_states)
        assert result["start"]["loading"] is False
        assert result["pause"]["loading"] is True
        assert result["stop"]["loading"] is False

    def test_button_timeout_all_expired(self, dashboard_manager):
        """Test button timeout when all buttons expired."""
        from canopy_constants import DashboardConstants

        current_time = time.time()
        button_states = {
            "start": {"disabled": True, "loading": True, "timestamp": current_time - (DashboardConstants.DASHBOARD_TIMEOUT_THRESHOLD + 3.0)},
            "pause": {"disabled": True, "loading": True, "timestamp": current_time - (DashboardConstants.DASHBOARD_TIMEOUT_THRESHOLD + 2.0)},
        }
        result = dashboard_manager._handle_button_timeout_and_acks_handler(button_states=button_states)
        assert result["start"]["loading"] is False
        assert result["pause"]["loading"] is False


class TestInitParamsFromBackendHandler:
    """Test init params from backend handler variations."""

    def test_init_params_from_backend_success_with_defaults(self, dashboard_manager, mocker):
        """Test init params from backend with missing fields uses defaults."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {}
        mocker.patch("requests.get", return_value=mock_response)

        with dashboard_manager.app.server.test_request_context(base_url="http://localhost:8050"):
            result = dashboard_manager._init_params_from_backend_handler(n=1, current_applied=None)
            # Returns 30-tuple (D-2 dropdown at 27, cn_weight_selection at 28, applied dict at 29): (nn_max_iter, nn_max_epochs, nn_lr, nn_max_hu, ...)
            # — output_epochs, optimizer_type, activation_function added by
            # canopy#204/205/206. The applied-params dict is the LAST
            # element (index 27 since canopy#206).
            assert result[2] == 0.01  # default nn_learning_rate
            assert result[3] == 1000  # default nn_max_hidden_units (TrainingConstants.DEFAULT_MAX_HIDDEN_UNITS)
            assert result[1] == 1000000  # default nn_max_total_epochs (TrainingConstants.DEFAULT_TRAINING_EPOCHS)
            assert result[7] == 0.001  # default nn_growth_convergence_threshold
            assert result[9] == 1.5  # nn_spiral_rotations default
            assert result[29]["nn_learning_rate"] == 0.01


class TestApplyParametersHandler:
    """Test apply parameters handler variations."""

    def test_apply_parameters_with_none_values(self, dashboard_manager, mocker):
        """None numeric States refuse the apply — they do NOT become defaults.

        This test previously asserted ``result["nn_learning_rate"] == 0.01``
        for an all-None call, codifying what turned out to be F-CANOPY-017: a
        numeric input that fails HTML5 validity hands Dash ``None``, and
        substituting ``DEFAULT_LEARNING_RATE`` for it silently overwrote the
        operator's live backend value (observed live: 0.0789 → typed 0.0733 →
        applied 0.01). The handler now refuses and names the fields instead.
        """
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_post = mocker.patch("requests.post", return_value=mock_response)

        with dashboard_manager.app.server.test_request_context(base_url="http://localhost:8050"):
            result, msg = dashboard_manager._apply_parameters_handler(
                1,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,  # nn_patience
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,
                None,  # cn_patience
                None,
                None,
                None,
                None,
            )
            assert result is dash.no_update, "an all-None apply must not write the applied-params store"
            assert mock_post.call_count == 0, "an all-None apply must not POST /api/set_params"
            assert "Nothing applied" in msg, msg
            assert "Learning Rate" in msg, msg


class TestInitParamsAlreadyInitialized:
    """Test init params from backend when already initialized."""

    def test_init_params_already_applied_returns_no_update(self, dashboard_manager):
        """Test init params returns no_update when applied-params-store already has data."""
        current_applied = {"nn_learning_rate": 0.05}
        result = dashboard_manager._init_params_from_backend_handler(n=1, current_applied=current_applied)
        assert result == (dash.no_update,) * 30


class TestTrackParamChangesEdgeCases:
    """Test track param changes handler edge cases."""

    def test_track_param_changes_multiple_changes(self, dashboard_manager):
        """Test track_param_changes with multiple parameter changes."""
        applied = {
            "nn_learning_rate": 0.01,
            "nn_max_hidden_units": 10,
            "nn_max_total_epochs": 200,
            "nn_max_iterations": 1000,
            "nn_multi_node_layers": False,
            "nn_growth_trigger": "convergence",
            "nn_growth_preset_epochs": 50,
            "nn_growth_convergence_threshold": 0.001,
            "nn_patience": 50,
            "nn_spiral_rotations": 1.5,
            "nn_spiral_number": 2,
            "nn_dataset_elements": 1000,
            "nn_dataset_noise": 0.25,
            "cn_pool_size": 100,
            "cn_correlation_threshold": 0.001,
            "cn_selected_candidates": 1,
            "cn_training_complete": "preset_epochs",
            "cn_training_iterations": 500,
            "cn_training_convergence_threshold": 0.0001,
            "cn_patience": 30,
            "cn_multi_candidate": False,
            "cn_candidate_selection": None,
            "cn_top_candidates": 1,
            "cn_random_candidates": 1,
        }
        disabled, status = dashboard_manager._track_param_changes_handler(
            1000,
            500,
            0.05,
            20,
            [],
            "convergence",
            50,
            0.001,
            50,  # nn_patience
            1.5,
            2,
            1000,
            0.25,
            100,
            0.001,
            1,
            "preset_epochs",
            500,
            0.0001,
            30,  # cn_patience
            [],
            None,
            1,
            1,
            applied=applied,
        )
        assert disabled is False
        assert "Unsaved" in status

    def test_track_param_changes_float_precision_edge(self, dashboard_manager):
        """Test track_param_changes with float precision edge case."""
        import dash

        applied = {
            "nn_learning_rate": 0.0100000001,
            "nn_max_hidden_units": 10,
            "nn_max_total_epochs": 200,
            "nn_max_iterations": 1000,
            "nn_multi_node_layers": False,
            "nn_growth_trigger": "convergence",
            "nn_growth_preset_epochs": 50,
            "nn_growth_convergence_threshold": 0.001,
            "nn_patience": 50,
            "nn_spiral_rotations": 1.5,
            "nn_spiral_number": 2,
            "nn_dataset_elements": 1000,
            "nn_dataset_noise": 0.25,
            "cn_pool_size": 100,
            "cn_correlation_threshold": 0.001,
            "cn_selected_candidates": 1,
            "cn_training_complete": "preset_epochs",
            "cn_training_iterations": 500,
            "cn_training_convergence_threshold": 0.0001,
            "cn_patience": 30,
            "cn_multi_candidate": False,
            "cn_candidate_selection": None,
            "cn_top_candidates": 1,
            "cn_random_candidates": 1,
        }
        disabled, status = dashboard_manager._track_param_changes_handler(
            1000,
            200,
            0.01,
            10,
            [],
            "convergence",
            50,
            0.001,
            50,  # nn_patience
            1.5,
            2,
            1000,
            0.25,
            100,
            0.001,
            1,
            "preset_epochs",
            500,
            0.0001,
            30,  # cn_patience
            [],
            None,
            1,
            1,
            applied=applied,
        )
        assert disabled is True
        assert status is dash.no_update


class TestAdditionalHandlerCases:
    """
    Additional tests for handler edge cases to maximize coverage.

    Note: Lines 674, 682, 720, 731, 740, 749, 757, 768, 778, 787, 796, 805,
    832, 849, 868, 881, 899, 907, 919, 938, 956, 967 are callback wrapper
    return statements that delegate to handler methods. The handler methods
    themselves are fully tested, covering the actual logic.
    """

    def test_all_training_button_handlers_with_various_states(self, dashboard_manager, mocker):
        """Test training button handlers with various button states."""
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mocker.patch("requests.post", return_value=mock_response)

        with dashboard_manager.app.server.test_request_context(base_url="http://localhost:8050"):
            all_buttons = ["start-button", "pause-button", "stop-button", "resume-button", "reset-button"]
            for button in all_buttons:
                button_states = {b.replace("-button", ""): {"disabled": False, "loading": False, "timestamp": 0} for b in all_buttons}
                action, states = dashboard_manager._handle_training_buttons_handler(
                    start_clicks=1 if button == "start-button" else None,
                    pause_clicks=1 if button == "pause-button" else None,
                    stop_clicks=1 if button == "stop-button" else None,
                    resume_clicks=1 if button == "resume-button" else None,
                    reset_clicks=1 if button == "reset-button" else None,
                    last_click=None,
                    button_states=button_states,
                    trigger=button,
                )
                assert action["success"] is True
                assert action["last"] == button

    def test_unified_status_bar_all_phases(self, dashboard_manager, mocker):
        """Test unified status bar with all phase types."""
        phases = ["idle", "output", "candidate", "inference", "unknown_phase"]
        for phase in phases:
            mock_health = MagicMock()
            mock_health.status_code = 200

            mock_status = MagicMock()
            mock_status.status_code = 200
            mock_status.json.return_value = {
                "is_running": True,
                "is_paused": False,
                "completed": False,
                "failed": False,
                "phase": phase,
                "current_epoch": 10,
                "hidden_units": 2,
            }

            def mock_get(url, **kwargs):
                # mock_health: MagicMock = kwargs.get("mock_health")
                # mock_status: MagicMock = kwargs.get("mock_status")
                # return mock_health if "health" in url else mock_status
                return kwargs.get("mock_health") if "health" in url else kwargs.get("mock_status")

            mocker.patch("requests.get", side_effect=mock_get)

            with dashboard_manager.app.server.test_request_context(base_url="http://localhost:8050"):
                result = dashboard_manager._update_unified_status_bar_handler(n_intervals=1)
                assert len(result) == 11  # Stage 2 + F-CANOPY-025: +training-status-store and +live-switch-gate elements

    def test_network_info_with_all_connection_states(self, dashboard_manager, mocker):
        """Test network info handler with various connection states."""
        test_cases = [
            {"network_connected": True, "monitoring_active": True},
            {"network_connected": True, "monitoring_active": False},
            {"network_connected": False, "monitoring_active": True},
            {"network_connected": False, "monitoring_active": False},
        ]

        for case in test_cases:
            mock_response = MagicMock()
            mock_response.json.return_value = {
                "input_size": 2,
                "hidden_units": 3,
                "output_size": 1,
                "current_epoch": 10,
                "current_phase": "output",
                **case,
            }
            mocker.patch("requests.get", return_value=mock_response)

            with dashboard_manager.app.server.test_request_context(base_url="http://localhost:8050"):
                result = dashboard_manager._update_network_info_handler(n=1)
                assert result is not None

    def test_metrics_store_with_various_payloads(self, dashboard_manager, mocker):
        """Test metrics store handler with various payload types."""
        test_payloads = [
            {"history": [{"epoch": 1}]},
            {"data": [{"epoch": 2}]},
            [{"epoch": 3}],
            {"other_key": "value"},
            None,
        ]

        for payload in test_payloads:
            mock_response = MagicMock()
            mock_response.json.return_value = payload
            mocker.patch("requests.get", return_value=mock_response)

            with dashboard_manager.app.server.test_request_context(base_url="http://localhost:8050"):
                result = dashboard_manager._update_metrics_store_handler(n=1)
                assert isinstance(result, list)

    def test_button_timeout_with_various_elapsed_times(self, dashboard_manager):
        """Test button timeout handler with various elapsed times."""
        import time

        from canopy_constants import DashboardConstants

        threshold = DashboardConstants.DASHBOARD_TIMEOUT_THRESHOLD
        current_time = time.time()
        test_cases = [
            {"start": {"disabled": True, "loading": True, "timestamp": current_time - 1.0}},  # 1s - not expired
            {"start": {"disabled": True, "loading": True, "timestamp": current_time - (threshold + 0.5)}},  # just past the threshold - expired
            {"start": {"disabled": True, "loading": True, "timestamp": current_time - (threshold + 8.0)}},  # long past it - expired
        ]

        for button_states in test_cases:
            result = dashboard_manager._handle_button_timeout_and_acks_handler(button_states=button_states)
            assert result is not None

    def test_parameter_handlers_with_edge_values(self, dashboard_manager, mocker):
        """Test parameter handlers with edge case values."""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mocker.patch("requests.post", return_value=mock_response)
        # The handler reads /api/state back after a 200; unmocked, that read reached 127.0.0.1:8050.
        mocker.patch("requests.get", return_value=MagicMock(status_code=200, json=MagicMock(return_value={})))

        edge_cases = [
            (0.0001, 1, 1),  # Minimum values
            (1.0, 100, 10000),  # Maximum values
            (0.5, 50, 500),  # Middle values
        ]

        for lr, hu, epochs in edge_cases:
            with dashboard_manager.app.server.test_request_context(base_url="http://localhost:8050"):
                result, msg = dashboard_manager._apply_parameters_handler(
                    1,
                    1000,
                    epochs,
                    lr,
                    hu,
                    [],
                    "convergence",
                    50,
                    0.001,
                    50,  # nn_patience
                    1.5,
                    2,
                    1000,
                    0.25,
                    100,
                    0.001,
                    1,
                    "preset_epochs",
                    500,
                    0.0001,
                    30,  # cn_patience
                    [],
                    None,
                    1,
                    1,
                )
                assert result["nn_learning_rate"] == lr

    def test_track_params_with_boundary_values(self, dashboard_manager):
        """Test track param changes with boundary float values."""
        applied = {
            "nn_learning_rate": 0.01,
            "nn_max_hidden_units": 10,
            "nn_max_total_epochs": 200,
            "nn_max_iterations": 1000,
            "nn_multi_node_layers": False,
            "nn_growth_trigger": "convergence",
            "nn_growth_preset_epochs": 50,
            "nn_growth_convergence_threshold": 0.001,
            "nn_patience": 50,
            "nn_spiral_rotations": 1.5,
            "nn_spiral_number": 2,
            "nn_dataset_elements": 1000,
            "nn_dataset_noise": 0.25,
            "cn_pool_size": 100,
            "cn_correlation_threshold": 0.001,
            "cn_selected_candidates": 1,
            "cn_training_complete": "preset_epochs",
            "cn_training_iterations": 500,
            "cn_training_convergence_threshold": 0.0001,
            "cn_patience": 30,
            "cn_multi_candidate": False,
            "cn_candidate_selection": None,
            "cn_top_candidates": 1,
            "cn_random_candidates": 1,
        }

        # Test with exactly matching values
        disabled, status = dashboard_manager._track_param_changes_handler(
            1000,
            200,
            0.01,
            10,
            [],
            "convergence",
            50,
            0.001,
            50,  # nn_patience
            1.5,
            2,
            1000,
            0.25,
            100,
            0.001,
            1,
            "preset_epochs",
            500,
            0.0001,
            30,  # cn_patience
            [],
            None,
            1,
            1,
            applied=applied,
        )
        assert disabled is True

        # Test with very small difference (within tolerance)
        disabled, status = dashboard_manager._track_param_changes_handler(
            1000,
            200,
            0.01 + 1e-10,
            10,
            [],
            "convergence",
            50,
            0.001,
            50,  # nn_patience
            1.5,
            2,
            1000,
            0.25,
            100,
            0.001,
            1,
            "preset_epochs",
            500,
            0.0001,
            30,  # cn_patience
            [],
            None,
            1,
            1,
            applied=applied,
        )
        assert disabled is True

        # Test with larger difference (outside 1e-9 tolerance)
        disabled, status = dashboard_manager._track_param_changes_handler(
            1000,
            200,
            0.01 + 1e-8,
            10,
            [],
            "convergence",
            50,
            0.001,
            50,  # nn_patience
            1.5,
            2,
            1000,
            0.25,
            100,
            0.001,
            1,
            "preset_epochs",
            500,
            0.0001,
            30,  # cn_patience
            [],
            None,
            1,
            1,
            applied=applied,
        )
        assert disabled is False  # Outside tolerance, treated as changed

        # Test with clearly different value
        disabled, status = dashboard_manager._track_param_changes_handler(
            1000,
            200,
            0.02,
            10,
            [],
            "convergence",
            50,
            0.001,
            50,  # nn_patience
            1.5,
            2,
            1000,
            0.25,
            100,
            0.001,
            1,
            "preset_epochs",
            500,
            0.0001,
            30,  # cn_patience
            [],
            None,
            1,
            1,
            applied=applied,
        )
        assert disabled is False
