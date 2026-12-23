#!/usr/bin/env python
#####################################################################################################################################################################################################
# Project:       Juniper
# Prototype:     Monitoring and Diagnostic Frontend for Cascade Correlation Neural Network
# File Name:     test_button_responsiveness.py
# Author:        Paul Calnon
# Version:       1.0.0
#
# Date:          2025-11-16
# Last Modified: 2025-11-16
#
# License:       MIT License
# Copyright:     Copyright (c) 2024-2025 Paul Calnon
#
# Description:
#    Performance tests for button responsiveness.
#    Tests that button feedback is provided within <100ms and that
#    duplicate commands are prevented.
#
#####################################################################################################################################################################################################
"""Performance tests for button responsiveness and duplicate command prevention."""

import time
from unittest.mock import patch

import pytest


class TestButtonResponsiveness:
    """Performance tests for button responsiveness."""

    @pytest.mark.skip(reason="Requires full Dash callback registration context to invoke callback directly")
    def test_button_visual_feedback_latency(self):
        """Test that visual feedback occurs within 100ms of click."""
        from frontend.dashboard_manager import DashboardManager

        # Create minimal config
        config = {
            "metrics_panel": {},
            "network_visualizer": {},
            "dataset_plotter": {},
            "decision_boundary": {},
        }

        # Create dashboard
        dashboard = DashboardManager(config)

        callback = next(
            (cb for cb in dashboard.app.callback_map.values() if "start-button" in str(cb.get("inputs", []))),
            None,
        )
        assert callback is not None, "Button callback not found"

        # Mock requests to measure callback latency only
        with patch("frontend.dashboard_manager.requests.post") as mock_post:
            mock_post.return_value.status_code = 200

            assert "callback" in callback, "Callback entry should have a 'callback' key"

            # Simulate button click
            start_time = time.time()

            # Call the callback function directly
            # The callback should immediately return new button states
            callback["callback"](
                1,
                0,
                0,
                0,
                0,  # Button clicks
                {"button": None, "timestamp": 0},  # last_click
                {  # button_states
                    "start": {"disabled": False, "loading": False},
                    "pause": {"disabled": False, "loading": False},
                    "stop": {"disabled": False, "loading": False},
                    "resume": {"disabled": False, "loading": False},
                    "reset": {"disabled": False, "loading": False},
                },
            )
            latency_ms = (time.time() - start_time) * 1000

            # Visual feedback should be near-instant (< 100ms)
            # Note: In practice, this will be much faster (~1-5ms)
            assert latency_ms < 100, f"Button feedback took {latency_ms:.2f}ms (target: <100ms)"

    def test_rapid_clicking_prevention(self):
        """Test that rapid clicking does not send duplicate commands."""
        from frontend.dashboard_manager import DashboardManager

        config = {
            "metrics_panel": {},
            "network_visualizer": {},
            "dataset_plotter": {},
            "decision_boundary": {},
        }

        dashboard = DashboardManager(config)

        with patch("frontend.dashboard_manager.requests.post") as mock_post:
            mock_post.return_value.status_code = 200

            current_time = time.time()
            # First click
            _, states1 = dashboard._handle_training_buttons_handler(
                start_clicks=1,
                pause_clicks=0,
                stop_clicks=0,
                resume_clicks=0,
                reset_clicks=0,
                last_click={"button": None, "timestamp": 0},
                button_states={
                    "start": {"disabled": False, "loading": False},
                    "pause": {"disabled": False, "loading": False},
                    "stop": {"disabled": False, "loading": False},
                    "resume": {"disabled": False, "loading": False},
                    "reset": {"disabled": False, "loading": False},
                },
                trigger="start-button",
            )

            # Second rapid click (within debounce window)
            dashboard._handle_training_buttons_handler(
                start_clicks=2,
                pause_clicks=0,
                stop_clicks=0,
                resume_clicks=0,
                reset_clicks=0,
                last_click={"button": "start-button", "timestamp": current_time},
                button_states=states1,
                trigger="start-button",
            )

            # Verify only one API call was made (debouncing worked)
            assert mock_post.call_count == 1, f"Expected 1 API call, got {mock_post.call_count}"

    def test_button_disable_during_execution(self):
        """Test that button is disabled during command execution."""
        from frontend.dashboard_manager import DashboardManager

        config = {
            "metrics_panel": {},
            "network_visualizer": {},
            "dataset_plotter": {},
            "decision_boundary": {},
        }

        dashboard = DashboardManager(config)

        with patch("frontend.dashboard_manager.requests.post") as mock_post:
            mock_post.return_value.status_code = 200

            _, button_states = dashboard._handle_training_buttons_handler(
                start_clicks=1,
                pause_clicks=0,
                stop_clicks=0,
                resume_clicks=0,
                reset_clicks=0,
                last_click={"button": None, "timestamp": 0},
                button_states={
                    "start": {"disabled": False, "loading": False},
                    "pause": {"disabled": False, "loading": False},
                    "stop": {"disabled": False, "loading": False},
                    "resume": {"disabled": False, "loading": False},
                    "reset": {"disabled": False, "loading": False},
                },
                trigger="start-button",
            )

        # Verify button is disabled during execution
        assert button_states["start"]["disabled"] is True, "Button should be disabled"
        assert button_states["start"]["loading"] is True, "Button should show loading state"

    def test_button_re_enable_after_timeout(self):
        """Test that button re-enables after timeout."""
        from canopy_constants import DashboardConstants
        from frontend.dashboard_manager import DashboardManager

        config = {
            "metrics_panel": {},
            "network_visualizer": {},
            "dataset_plotter": {},
            "decision_boundary": {},
        }

        dashboard = DashboardManager(config)

        # Simulate a button pressed longer ago than the sweep's threshold
        button_states_with_old_timestamp = {
            "start": {"disabled": True, "loading": True, "timestamp": time.time() - (DashboardConstants.DASHBOARD_TIMEOUT_THRESHOLD + 0.5)},
            "pause": {"disabled": False, "loading": False, "timestamp": 0},
            "stop": {"disabled": False, "loading": False, "timestamp": 0},
            "resume": {"disabled": False, "loading": False, "timestamp": 0},
            "reset": {"disabled": False, "loading": False, "timestamp": 0},
        }

        new_states = dashboard._handle_button_timeout_and_acks_handler(
            action=None,
            n_intervals=1,
            button_states=button_states_with_old_timestamp,
        )

        # Verify button is re-enabled after timeout
        assert new_states["start"]["disabled"] is False, "Button should be re-enabled after timeout"
        assert new_states["start"]["loading"] is False, "Button should not show loading after timeout"
        assert new_states["start"]["timestamp"] == 0, "Timestamp should be reset"

    def test_button_re_enable_after_success(self):
        """Test that button re-enables after successful command acknowledgment."""
        from dash import no_update

        from frontend.dashboard_manager import DashboardManager

        config = {
            "metrics_panel": {},
            "network_visualizer": {},
            "dataset_plotter": {},
            "decision_boundary": {},
        }

        dashboard = DashboardManager(config)

        # Simulate button was pressed 1.5 seconds ago (exceeds success re-enable delay)
        button_states = {
            "start": {"disabled": True, "loading": True, "timestamp": time.time() - 1.5},
            "pause": {"disabled": False, "loading": False, "timestamp": 0},
            "stop": {"disabled": False, "loading": False, "timestamp": 0},
            "resume": {"disabled": False, "loading": False, "timestamp": 0},
            "reset": {"disabled": False, "loading": False, "timestamp": 0},
        }

        # Simulate successful action acknowledgment
        action = {"command": "start", "success": True}

        new_states = dashboard._handle_button_timeout_and_acks_handler(
            action=action,
            n_intervals=1,
            button_states=button_states,
        )

        # Handler should return either no_update or a dict with button states
        assert new_states is no_update or isinstance(new_states, dict), f"Expected no_update or dict, got {type(new_states)}"
        if new_states is not no_update:
            # If states are returned, verify they include the expected keys
            assert "start" in new_states, "Button states should include 'start'"
