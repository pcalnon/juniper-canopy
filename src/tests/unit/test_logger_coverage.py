#!/usr/bin/env python
#####################################################################
# Project:       Juniper
# Prototype:     Monitoring and Diagnostic Frontend for Cascade Correlation Neural Network
# File Name:     test_logger_coverage.py
# Author:        Paul Calnon (via Amp AI)
# Version:       1.1.0
# Date:          2025-11-18
# Last Modified: 2026-12-30
# License:       MIT License
# Copyright:     Copyright (c) 2024-2025 Paul Calnon
# Description:   Comprehensive coverage tests for logger module
#####################################################################
"""Comprehensive coverage tests for logger.py.

Since PR 3.1 of juniper-ml's logging plan the family's loggers own no handlers: the process's sinks, installed by
``CascorLogger.configure`` through juniper-logging, write every record. Each test below keeps the name it had when a
logger owned a console handler and a ``<name>.log`` file, and asserts what is true of the same subject now.
"""

import io
import json
import logging
import logging.handlers
import os
import re
import sys
from pathlib import Path

# Add src to path
src_dir = Path(__file__).parents[2]
sys.path.insert(0, str(src_dir))

import pytest  # noqa: E402
import yaml  # noqa: E402
from juniper_logging import LEVELS, BestEffortFileHandler  # noqa: E402

from logger.logger import (  # noqa: E402
    LOG_FILE_NAME,
    CascorLogger,
    JsonFormatter,
    LoggerFactory,
    LoggingConfig,
    PerformanceLogger,
    SystemLogger,
    TrainingLogger,
    UILogger,
    configure_logging,
    get_logger,
    get_system_logger,
    get_training_logger,
    get_ui_logger,
)

ISO_UTC = re.compile(r"\(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z\)")
THIS_FILE = Path(__file__).name


class _Tty(io.StringIO):
    """A stream that says it is a terminal."""

    def isatty(self) -> bool:
        return True


@pytest.fixture
def tmp_log_dir(canopy_log_dir):
    """Custom-mode logging into a temporary log directory."""
    return str(canopy_log_dir)


@pytest.fixture
def test_config():
    """The ``logging`` section of an application config: juniper-logging's parameters, flat."""
    return {"level": "WARNING", "format": "text", "console": True}


def _log_text() -> str:
    """What this process's custom-mode log file holds."""
    return CascorLogger.log_file().read_text(encoding="utf-8")


def _last(caplog, name: str) -> logging.LogRecord:
    """The newest record of the logger ``name``."""
    return [record for record in caplog.records if record.name == name][-1]


class TestCascorLoggerBasics:
    """Test basic CascorLogger functionality."""

    def test_logger_initialization(self, tmp_log_dir, test_config):
        """Should initialize a logger over the stdlib logger of its name, with no handler of its own."""
        logger = CascorLogger("test_logger")
        assert logger is not None
        assert logger.name == "test_logger"
        assert logger.logger is logging.getLogger("test_logger")
        assert logger.logger.handlers == []

    def test_logger_default_levels(self, tmp_log_dir):
        """Should filter at the class level by default: the logger has no level of its own."""
        logger = CascorLogger("test_default_levels")
        assert logger.logger.level == logging.NOTSET
        assert logger.level == CascorLogger.get_level()

    def test_logger_custom_levels(self, tmp_log_dir, test_config):
        """Should use its own level when given one, above the class level."""
        logger = CascorLogger("test_custom_levels", level="ERROR")
        try:
            assert logger.level == "ERROR"
            assert not logger.logger.isEnabledFor(logging.WARNING)
            assert logger.logger.isEnabledFor(logging.ERROR)
            assert CascorLogger.get_level() != "ERROR"
        finally:
            logger.level = None
        assert logger.level == CascorLogger.get_level()


class TestLoggingLevels:
    """Test logging at each level."""

    def test_debug_logging(self, tmp_log_dir, test_config):
        """Should log debug messages."""
        CascorLogger.set_level("DEBUG")
        CascorLogger("test").debug("Test debug message")
        assert "[DEBUG] Test debug message" in _log_text()

    def test_info_logging(self, tmp_log_dir, test_config):
        """Should log info messages."""
        CascorLogger("test").info("Test info message")
        assert "[INFO] Test info message" in _log_text()

    def test_warning_logging(self, tmp_log_dir, test_config):
        """Should log warning messages."""
        CascorLogger("test").warning("Test warning message")
        assert "[WARNING] Test warning message" in _log_text()

    def test_error_logging(self, tmp_log_dir, test_config):
        """Should log error messages."""
        CascorLogger("test").error("Test error message")
        assert "[ERROR] Test error message" in _log_text()

    def test_critical_logging(self, tmp_log_dir, test_config):
        """Should log critical messages."""
        CascorLogger("test").critical("Test critical message")
        assert "[CRITICAL] Test critical message" in _log_text()

    def test_fatal_logging(self, tmp_log_dir, test_config):
        """Should log fatal messages, at 60: above CRITICAL, and named FATAL."""
        CascorLogger("test").fatal("Test fatal message")
        assert "[FATAL] Test fatal message" in _log_text()
        assert CascorLogger.FATAL_LEVEL == LEVELS["FATAL"] == 60

    def test_verbose_logging(self, tmp_log_dir, test_config):
        """Should log verbose messages once the level admits them, and not before."""
        logger = CascorLogger("test")
        CascorLogger.set_level("DEBUG")
        logger.verbose("Test verbose message, filtered")
        CascorLogger.set_level("VERBOSE")
        logger.verbose("Test verbose message")
        text = _log_text()
        assert "[VERBOSE] Test verbose message" in text
        assert "filtered" not in text

    def test_trace_logging(self, tmp_log_dir, test_config):
        """Should log trace messages."""
        CascorLogger.set_level("TRACE")
        CascorLogger("test").trace("Test trace message")
        assert "[TRACE] Test trace message" in _log_text()


class TestErrorLoggingWithException:
    """Test error logging with exception details."""

    def test_error_with_exception(self, tmp_log_dir, test_config, caplog):
        """Should log error with exception details."""
        logger = CascorLogger("test_error_exception")
        try:
            raise ValueError("Test exception")
        except ValueError as e:
            logger.error("An error occurred", exception=e)
        record = _last(caplog, "test_error_exception")
        assert record.context_data == {"exception_type": "ValueError", "exception_message": "Test exception"}
        assert "[ERROR] An error occurred" in _log_text()

    def test_error_without_exception(self, tmp_log_dir, test_config, caplog):
        """Should log error without exception."""
        CascorLogger("test_error_plain").error("Error without exception")
        assert _last(caplog, "test_error_plain").context_data == {}
        assert "[ERROR] Error without exception" in _log_text()


class TestLazyArgsFormatting:
    """PERF-CN-02: CascorLogger supports stdlib-style lazy `%s` formatting via `*args`."""

    def test_info_lazy_formatting_renders_in_log_file(self, tmp_log_dir, test_config):
        """`logger.info("hello %s %d", "world", 42)` interpolates lazily and emits."""
        logger = CascorLogger("test_lazy_info")
        logger.info("hello %s %d", "world", 42)

        log_file = CascorLogger.log_file()
        contents = log_file.read_text(encoding="utf-8")
        assert "hello world 42" in contents

    def test_warning_lazy_formatting_renders(self, tmp_log_dir, test_config):
        """warning() also threads `*args` through to LogRecord.getMessage()."""
        logger = CascorLogger("test_lazy_warn")
        logger.warning("retry %d/%d for %s", 3, 5, "endpoint")

        log_file = CascorLogger.log_file()
        contents = log_file.read_text(encoding="utf-8")
        assert "retry 3/5 for endpoint" in contents

    def test_error_with_exception_and_args(self, tmp_log_dir, test_config):
        """`exception=` keyword survives the `*args` extension."""
        logger = CascorLogger("test_lazy_err")
        try:
            raise ValueError("boom")
        except ValueError as e:
            logger.error("op %s failed for %s", "save", "/tmp/x", exception=e)

        log_file = CascorLogger.log_file()
        contents = log_file.read_text(encoding="utf-8")
        assert "op save failed for /tmp/x" in contents

    def test_legacy_single_arg_call_still_works(self, tmp_log_dir, test_config):
        """Existing callers passing only `(message)` are unaffected."""
        logger = CascorLogger("test_lazy_legacy")
        logger.info("plain message, no interpolation")

        log_file = CascorLogger.log_file()
        contents = log_file.read_text(encoding="utf-8")
        assert "plain message, no interpolation" in contents

    def test_short_circuits_below_level(self, tmp_log_dir, test_config):
        """`isEnabledFor` short-circuit must skip record construction below
        threshold so deferred formatting actually pays off."""
        from unittest.mock import patch

        logger = CascorLogger("test_lazy_skip")
        # Force the underlying stdlib logger above DEBUG.
        logger.logger.setLevel("INFO")

        called = {"makeRecord": 0}
        original_makeRecord = logger.logger.makeRecord

        def counting_makeRecord(*a, **kw):
            called["makeRecord"] += 1
            return original_makeRecord(*a, **kw)

        try:
            with patch.object(logger.logger, "makeRecord", side_effect=counting_makeRecord):
                logger.debug("expensive %s", "thing")
                logger.info("emitted %s", "thing")
        finally:
            logger.level = None

        # The DEBUG call must NOT have built a record; the INFO call must have.
        assert called["makeRecord"] == 1


class TestFileHandlers:
    """Test the process's log file."""

    def test_file_handler_creates_log_file(self, tmp_log_dir, test_config):
        """The first record should create the process's own file, named with its PID, in the directory set."""
        logger = CascorLogger("test_file")
        logger.info("Test message")

        log_file = CascorLogger.log_file()
        assert log_file.exists()
        assert log_file == Path(tmp_log_dir).resolve() / LOG_FILE_NAME.format(pid=os.getpid())
        # The file's first record is the setup's own, naming the mode and the file (LR-06).
        assert f"logging: mode=custom format=text level={CascorLogger.get_level()} directory={log_file.parent} file={log_file}" in _log_text().splitlines()[0]

    def test_log_rotation_config(self, tmp_log_dir):
        """Should have one handler that writes the process's file, and none that rotates it (LR-44)."""
        CascorLogger("test").info("Test message")
        root = logging.getLogger()
        writers = [h for h in root.handlers if isinstance(h, BestEffortFileHandler)]
        assert len(writers) == 1
        assert writers[0].path() == CascorLogger.log_file()
        assert not [h for h in root.handlers + logging.getLogger("test").handlers if isinstance(h, logging.handlers.BaseRotatingHandler)]


class TestNoDuplicateHandlers:
    """Test that handlers are not duplicated."""

    def test_no_duplicate_handlers_on_reinitialization(self, tmp_log_dir, test_config):
        """Should not add duplicate handlers."""
        root = logging.getLogger()
        logger1 = CascorLogger("same_name")
        handler_count1 = len(logger1.logger.handlers) + len(root.handlers)

        logger2 = CascorLogger("same_name")
        CascorLogger.configure()
        handler_count2 = len(logger2.logger.handlers) + len(root.handlers)

        # Should have same number of handlers
        assert handler_count1 == handler_count2
        assert logger1.logger is logger2.logger


class TestColoredFormatter:
    """Test the console's decoration, which juniper-logging adds on a terminal only (LR-05)."""

    def test_colored_formatter_formats_record(self, tmp_log_dir, monkeypatch):
        """Should colour the level on a terminal, and leave the file plain."""
        terminal = _Tty()
        with monkeypatch.context() as patched:
            patched.setattr(sys, "stdout", terminal)
            CascorLogger("test").info("Test message")
        line = next(line for line in terminal.getvalue().splitlines() if "Test message" in line)
        assert "[\033[32mINFO\033[0m] Test message" in line
        assert "\033" not in _log_text()

    def test_colored_formatter_all_levels(self, tmp_log_dir, monkeypatch):
        """Should format all log levels."""
        CascorLogger.set_level("TRACE")
        terminal = _Tty()
        logger = CascorLogger("test")
        with monkeypatch.context() as patched:
            patched.setattr(sys, "stdout", terminal)
            for level_name in ["TRACE", "VERBOSE", "DEBUG", "INFO", "STATUS", "WARNING", "ERROR", "CRITICAL", "FATAL"]:
                getattr(logger, level_name.lower())(f"Test {level_name}")
        for level_name in ["TRACE", "VERBOSE", "DEBUG", "INFO", "STATUS", "WARNING", "ERROR", "CRITICAL", "FATAL"]:
            line = next(line for line in terminal.getvalue().splitlines() if f"Test {level_name}" in line)
            assert f"m{level_name}\033[0m]" in line
            assert f"[{level_name}] Test {level_name}" in _log_text()


class TestJsonFormatter:
    """Test JsonFormatter."""

    def test_json_formatter_creates_json(self):
        """Should format log record as JSON."""
        formatter = JsonFormatter()
        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname="test.py",
            lineno=10,
            msg="Test message",
            args=(),
            exc_info=None,
        )
        formatted = formatter.format(record)

        data = json.loads(formatted)
        assert data["message"] == "Test message"
        assert data["level"] == "INFO"
        assert data["service"] == "juniper-canopy"
        assert "context_data" not in data

    def test_json_formatter_includes_context(self):
        """Should include context data in JSON."""
        formatter = JsonFormatter()
        record = logging.LogRecord(
            name="test",
            level=logging.INFO,
            pathname="test.py",
            lineno=10,
            msg="Test message",
            args=(),
            exc_info=None,
        )
        record.context_data = {"key": "value"}
        formatted = formatter.format(record)

        data = json.loads(formatted)
        assert "context_data" in data
        assert data["context_data"]["key"] == "value"


class TestTimestampFormat:
    """Test timestamp formatting."""

    def test_timestamp_in_log_message(self, tmp_log_dir, test_config):
        """Log messages should carry the ISO 8601 UTC timestamp with milliseconds."""
        logger = CascorLogger("test")
        logger.info("Test with timestamp")
        line = next(line for line in _log_text().splitlines() if "Test with timestamp" in line)
        assert ISO_UTC.search(line), line


class TestTrainingLogger:
    """Test specialized TrainingLogger."""

    def test_training_logger_initialization(self, tmp_log_dir, test_config):
        """Should initialize TrainingLogger."""
        logger = TrainingLogger()
        assert logger.name == "training"

    def test_log_epoch_start(self, tmp_log_dir, test_config, caplog):
        """Should log epoch start, naming this file as the call site (LR-52)."""
        logger = TrainingLogger()
        logger.log_epoch_start(epoch=1, total_epochs=100)
        record = _last(caplog, "training")
        assert record.getMessage() == "Starting epoch 1/100"
        assert record.context_data == {"epoch": 1, "total_epochs": 100, "event_type": "epoch_start"}
        assert (record.filename, record.funcName) == (THIS_FILE, "test_log_epoch_start")

    def test_log_epoch_metrics(self, tmp_log_dir, test_config, caplog):
        """Should log epoch metrics."""
        logger = TrainingLogger()
        metrics = {"loss": 0.5, "accuracy": 0.85}
        logger.log_epoch_metrics(epoch=1, metrics=metrics)
        record = _last(caplog, "training")
        assert record.getMessage() == "Epoch 1 completed - loss: 0.5000, accuracy: 0.8500"
        assert record.context_data["metrics"] == metrics

    def test_log_cascade_event(self, tmp_log_dir, test_config, caplog):
        """Should log cascade events."""
        logger = TrainingLogger()
        logger.log_cascade_event("unit_added", {"unit_id": 5})
        record = _last(caplog, "training")
        assert record.getMessage() == "Cascade event: unit_added"
        assert record.context_data["details"] == {"unit_id": 5}

    def test_log_network_topology_change(self, tmp_log_dir, test_config, caplog):
        """Should log topology changes."""
        logger = TrainingLogger()
        old = {"hidden_units": 3}
        new = {"hidden_units": 4}
        logger.log_network_topology_change(old, new)
        record = _last(caplog, "training")
        assert record.getMessage() == "Network topology changed"
        assert (record.context_data["old_structure"], record.context_data["new_structure"]) == (old, new)


class TestUILogger:
    """Test specialized UILogger."""

    def test_ui_logger_initialization(self, tmp_log_dir, test_config):
        """Should initialize UILogger."""
        logger = UILogger()
        assert logger.name == "ui"

    def test_log_user_action(self, tmp_log_dir, test_config, caplog):
        """Should log user actions."""
        logger = UILogger()
        logger.log_user_action("click", "button", {"button_id": "start"})
        record = _last(caplog, "ui")
        assert record.getMessage() == "User action: click on button"
        assert record.context_data["details"] == {"button_id": "start"}

    def test_log_configuration_change(self, tmp_log_dir, test_config, caplog):
        """Should log configuration changes."""
        logger = UILogger()
        logger.log_configuration_change("learning_rate", 0.01, 0.02)
        record = _last(caplog, "ui")
        assert record.getMessage() == "Configuration changed: learning_rate = 0.01 → 0.02"
        assert record.context_data["event_type"] == "config_change"

    def test_log_visualization_update(self, tmp_log_dir, test_config, caplog):
        """Should log visualization updates, at DEBUG."""
        CascorLogger.set_level("DEBUG")
        logger = UILogger()
        logger.log_visualization_update("metrics_panel", "refresh")
        record = _last(caplog, "ui")
        assert (record.levelname, record.getMessage()) == ("DEBUG", "Visualization update: metrics_panel - refresh")


class TestSystemLogger:
    """Test specialized SystemLogger."""

    def test_system_logger_initialization(self, tmp_log_dir, test_config):
        """Should initialize SystemLogger."""
        logger = SystemLogger()
        assert logger.name == "system"

    def test_log_startup_sequence(self, tmp_log_dir, test_config, caplog):
        """Should log startup sequence."""
        logger = SystemLogger()
        logger.log_startup_sequence(["backend", "frontend", "websocket"])
        record = _last(caplog, "system")
        assert record.getMessage() == "Application startup - Components: backend, frontend, websocket"
        assert (record.filename, record.funcName) == (THIS_FILE, "test_log_startup_sequence")

    def test_log_performance_metrics(self, tmp_log_dir, test_config, caplog):
        """Should log performance metrics."""
        CascorLogger.set_level("DEBUG")
        logger = SystemLogger()
        metrics = {"cpu_percent": 45.2, "memory_mb": 512.0}
        logger.log_performance_metrics("training_loop", metrics)
        record = _last(caplog, "system")
        assert record.getMessage() == "Performance metrics for training_loop"
        assert record.context_data["metrics"] == metrics

    def test_log_websocket_connection(self, tmp_log_dir, test_config, caplog):
        """Should log WebSocket connections."""
        logger = SystemLogger()
        logger.log_websocket_connection("client_123", "connect")
        record = _last(caplog, "system")
        assert record.getMessage() == "WebSocket connect: client_123"
        assert record.context_data["connection_event"] == "connect"

    def test_log_system_resource_usage(self, tmp_log_dir, test_config, caplog):
        """Should log system resources."""
        CascorLogger.set_level("DEBUG")
        logger = SystemLogger()
        logger.log_system_resource_usage(cpu_percent=50.0, memory_mb=1024.0)
        assert _last(caplog, "system").getMessage() == "System resources - CPU: 50.0%, Memory: 1024.0MB"


class TestPerformanceLogger:
    """Test PerformanceLogger."""

    def test_time_operation_success(self, tmp_log_dir, test_config, caplog):
        """Should time successful operations."""
        CascorLogger.set_level("DEBUG")
        base_logger = CascorLogger("test_perf")
        perf_logger = PerformanceLogger(base_logger)

        with perf_logger.time_operation("test_operation"):
            pass  # Operation completes successfully
        record = _last(caplog, "test_perf")
        assert record.getMessage().startswith("Operation completed: test_operation (")
        assert record.context_data["status"] == "success"
        # It is a CascorLogger itself, on its base logger's name: an inherited method writes there.
        perf_logger.info("inherited call")
        assert (_last(caplog, "test_perf").getMessage(), perf_logger.name) == ("inherited call", "test_perf")

    def test_time_operation_failure(self, tmp_log_dir, test_config, caplog):
        """Should time failed operations."""
        base_logger = CascorLogger("test_perf")
        perf_logger = PerformanceLogger(base_logger)

        def failing_operation():
            with perf_logger.time_operation("failing_operation"):
                raise ValueError("Test error")

        # The call form, so a static analyzer does not read the assertions below as unreachable.
        pytest.raises(ValueError, failing_operation)
        record = _last(caplog, "test_perf")
        assert (record.levelname, record.context_data["status"], record.context_data["exception_type"]) == ("ERROR", "error", "ValueError")

    def test_log_memory_usage(self, tmp_log_dir, test_config, caplog):
        """Should log memory usage."""
        CascorLogger.set_level("DEBUG")
        base_logger = CascorLogger("test_perf")
        perf_logger = PerformanceLogger(base_logger)
        perf_logger.log_memory_usage("test_component")
        record = _last(caplog, "test_perf")
        assert record.getMessage().startswith("Memory usage - test_component: ")
        assert (record.filename, record.funcName) == (THIS_FILE, "test_log_memory_usage")


class TestLoggingConfig:
    """Test LoggingConfig."""

    def test_logging_config_loads_defaults(self):
        """Should load a config that sets nothing when the file is missing."""
        config = LoggingConfig(config_path="nonexistent.yaml")
        assert "logging" in config.config
        assert config.get_logger_config() == {}

    def test_get_logger_config(self, tmp_path, test_config):
        """Should give every category the parameters the file sets, and nothing else."""
        config_file = tmp_path / "app_config.yaml"
        config_file.write_text(yaml.safe_dump({"logging": {**test_config, "console_colour": "blue"}, "server": {"port": 8050}}))
        config = LoggingConfig(config_path=str(config_file))
        logger_config = config.get_logger_config("training")
        assert logger_config == test_config
        assert config.get_logger_config("ui") == logger_config
        assert LoggingConfig(config_path="nonexistent.yaml").get_logger_config("training") == {}


class TestLoggerFactory:
    """Test LoggerFactory."""

    def test_get_training_logger(self):
        """Should create TrainingLogger."""
        factory = LoggerFactory()
        logger = factory.get_training_logger()
        assert isinstance(logger, TrainingLogger)

    def test_get_ui_logger(self):
        """Should create UILogger."""
        factory = LoggerFactory()
        logger = factory.get_ui_logger()
        assert isinstance(logger, UILogger)

    def test_get_system_logger(self):
        """Should create SystemLogger."""
        factory = LoggerFactory()
        logger = factory.get_system_logger()
        assert isinstance(logger, SystemLogger)

    def test_get_custom_logger(self):
        """Should create custom logger."""
        factory = LoggerFactory()
        logger = factory.get_custom_logger("custom_name")
        assert isinstance(logger, CascorLogger)
        assert logger.name == "custom_name"


class TestConvenienceFunctions:
    """Test convenience functions."""

    def test_get_training_logger_function(self):
        """get_training_logger should return TrainingLogger."""
        logger = get_training_logger()
        assert isinstance(logger, TrainingLogger)

    def test_get_ui_logger_function(self):
        """get_ui_logger should return UILogger."""
        logger = get_ui_logger()
        assert isinstance(logger, UILogger)

    def test_get_system_logger_function(self):
        """get_system_logger should return SystemLogger."""
        logger = get_system_logger()
        assert isinstance(logger, SystemLogger)

    def test_get_logger_function(self):
        """get_logger should return CascorLogger."""
        logger = get_logger("custom")
        assert isinstance(logger, CascorLogger)


class TestContextManager:
    """Test context manager for logging."""

    def test_logging_context(self, tmp_log_dir, test_config, caplog):
        """Should add context to log entries, and stop at the end of the block."""
        logger = CascorLogger("test_context")
        with logger.context(user_id="123", session_id="abc"):
            logger.info("Test with context", step=1)
        logger.info("Test after context")
        inside, after = [record for record in caplog.records if record.name == "test_context"][-2:]
        assert inside.context_data == {"user_id": "123", "session_id": "abc", "step": 1}
        assert after.context_data == {}
        assert (inside.filename, inside.funcName) == (THIS_FILE, "test_logging_context")


class TestClassSettings:
    """The class setters and getters (LR-20), first-use setup, and the two routes into the application layers."""

    def test_each_setter_is_read_back_by_its_getter(self, tmp_log_dir):
        """Should resolve every class setting at once: the getter and the sink both follow the setter."""
        CascorLogger.set_format("json")
        CascorLogger.set_console(False)
        CascorLogger.set_file("renamed.{pid}.log")
        assert (CascorLogger.get_format(), CascorLogger.get_console(), CascorLogger.get_file()) == ("json", False, "renamed.{pid}.log")
        assert CascorLogger.get_dir() == Path(tmp_log_dir)
        assert CascorLogger.log_file() == Path(tmp_log_dir) / f"renamed.{os.getpid()}.log"

        CascorLogger("class_settings").warning("written as json")
        entry = json.loads(_log_text().splitlines()[-1])
        assert (entry["logger"], entry["level"], entry["message"]) == ("class_settings", "WARNING", "written as json")

    def test_none_clears_a_class_setting(self, tmp_log_dir):
        """Should fall back to the layer below when a setter is given ``None``."""
        below = CascorLogger.get_format()
        CascorLogger.set_format("json")
        assert CascorLogger.get_format() == "json"
        CascorLogger.set_format(None)
        assert CascorLogger.get_format() == below

    def test_a_refused_value_raises_and_keeps_the_setting_it_replaced(self, tmp_log_dir):
        """Should refuse an unknown value by name, and leave both a set and an unset parameter as they were."""
        assert CascorLogger.get_mode() == "custom"  # set by the fixture
        with pytest.raises(ValueError, match="carbon"):
            CascorLogger.set_mode("carbon")
        CascorLogger.configure()  # the refused value is gone: a later setup resolves without it
        assert CascorLogger.get_mode() == "custom"

        below = CascorLogger.get_format()  # no class setting
        with pytest.raises(ValueError, match="xml"):
            CascorLogger.set_format("xml")
        CascorLogger.configure()
        assert CascorLogger.get_format() == below
        CascorLogger("class_settings").warning("still logging")
        assert "still logging" in _log_text()

    def test_first_use_sets_logging_up(self, monkeypatch):
        """Should set the process's logging up when the first record is logged, not at import."""
        monkeypatch.setattr(CascorLogger, "_setup", None)
        monkeypatch.setattr(CascorLogger, "_setup_failed", False)
        CascorLogger("first_use").info("first record")
        assert CascorLogger._setup is not None

    def test_a_refused_setting_at_first_use_never_reaches_the_caller(self, monkeypatch, capsys):
        """A record must not fail its caller: a refused environment value is reported once on stderr (LR-42)."""
        monkeypatch.setattr(CascorLogger, "_setup", None)
        monkeypatch.setattr(CascorLogger, "_setup_failed", False)
        monkeypatch.setenv("JUNIPER_CANOPY_LOG_FORMAT", "xml")
        logger = CascorLogger("first_use")
        logger.error("first record")
        logger.error("second record")
        err = capsys.readouterr().err
        assert err.count("juniper-canopy logging is not set up") == 1
        assert "JUNIPER_CANOPY_LOG_FORMAT" in err

    def test_configure_logging_exports_a_settings_value_the_environment_lacks(self, tmp_log_dir, monkeypatch):
        """Should put a Settings value in the application-environment layer, and never over a value already there."""
        monkeypatch.delenv("JUNIPER_CANOPY_LOG_LEVEL", raising=False)
        configure_logging("ERROR", None)
        assert os.environ["JUNIPER_CANOPY_LOG_LEVEL"] == "ERROR"
        assert CascorLogger.get_level() == "ERROR"
        assert "JUNIPER_CANOPY_LOG_FORMAT" not in os.environ

        configure_logging("DEBUG", None)
        assert os.environ["JUNIPER_CANOPY_LOG_LEVEL"] == "ERROR"
        assert CascorLogger.get_level() == "ERROR"

    def test_a_factory_given_a_config_path_makes_it_the_application_config(self, tmp_log_dir, tmp_path, monkeypatch):
        """Should resolve the family from the file a ``LoggerFactory`` names, below the environment."""
        config_file = tmp_path / "app_config.yaml"
        config_file.write_text(yaml.safe_dump({"logging": {"level": "ERROR"}}))
        monkeypatch.setattr(CascorLogger, "_config_path", CascorLogger._config_path)
        monkeypatch.delenv("JUNIPER_CANOPY_LOG_LEVEL", raising=False)

        factory = LoggerFactory(config_path=str(config_file))
        CascorLogger.configure()
        assert factory.config_manager.get_logger_config() == {"level": "ERROR"}
        assert CascorLogger.get_level() == "ERROR"

        monkeypatch.setenv("JUNIPER_CANOPY_LOG_LEVEL", "WARNING")
        CascorLogger.configure()
        assert CascorLogger.get_level() == "WARNING"
