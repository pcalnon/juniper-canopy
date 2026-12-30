#!/usr/bin/env python
#####################################################################
# Project:       Juniper
# Prototype:     Monitoring and Diagnostic Frontend for Cascade Correlation Neural Network
# File Name:     test_logger_coverage_95.py
# Author:        Paul Calnon (via Amp AI)
# Version:       1.0.0
# Date:          2025-01-29
# Last Modified: 2026-12-30
# License:       MIT License
# Copyright:     Copyright (c) 2024-2025 Paul Calnon
# Description:   Additional coverage tests for logger.py to reach 95%+ coverage
#                Targets specific uncovered branches and edge cases
#####################################################################
"""Additional coverage tests for logger.py.

Written against the logger that owned a console handler and a ``<name>.log`` file per instance, configured by a nested
``console`` / ``file`` / ``global`` mapping. Since PR 3.1 of juniper-ml's logging plan the process has one set of sinks,
installed through juniper-logging, and six settings. Each test keeps its name and asserts what is true of the same
subject now:

- console colour: juniper-logging colours the level on a terminal only (LR-05)
- a handler switched off: 12-factor mode opens no file; custom mode can drop the console (LR-02, LR-46)
- the log directory: created at the first record, and a path that cannot be one never raises (LR-41, LR-42)
- LoggingConfig: the flat ``logging`` section of the application config, below every environment variable (LR-31)
- format strings: one line shape and one timestamp, in the file, on the console and in 12-factor mode (LR-03)
"""

import io
import logging
import logging.handlers
import os
import re
import sys
from pathlib import Path
from unittest import mock

import pytest
import yaml
from juniper_logging import BestEffortFileHandler, StdoutHandler, TextFormatter

# Add src to path
src_dir = Path(__file__).parents[2]
sys.path.insert(0, str(src_dir))

from logger.logger import (  # noqa: E402
    CascorLogger,
    LoggingConfig,
)

ISO_UTC = re.compile(r"\(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z\)")


class _Tty(io.StringIO):
    """A stream that says it is a terminal."""

    def isatty(self) -> bool:
        return True


@pytest.fixture
def tmp_log_dir(canopy_log_dir):
    """Custom-mode logging into a temporary log directory."""
    return str(canopy_log_dir)


@pytest.fixture
def fresh_logger_name():
    """Generate unique logger name to avoid handler conflicts."""
    import uuid

    return f"test_logger_{uuid.uuid4().hex[:8]}"


def _log_text() -> str:
    """What this process's custom-mode log file holds."""
    return CascorLogger.log_file().read_text(encoding="utf-8")


def _line(text: str, needle: str) -> str:
    return next(line for line in text.splitlines() if needle in line)


def _write_config(path: Path, logging_section) -> str:
    path.write_text(yaml.safe_dump({"logging": logging_section}), encoding="utf-8")
    return str(path)


class TestConsoleNotColored:
    """Test the console's decoration: none when it is piped, colour on a terminal."""

    def test_console_without_color(self, tmp_log_dir, fresh_logger_name, capsys):
        """Should write the plain line when the console is not a terminal."""
        logger = CascorLogger(fresh_logger_name)
        logger.info("Test message without color")

        line = _line(capsys.readouterr().out, "Test message without color")
        assert "\033" not in line
        assert "[INFO] Test message without color" in line

        # The console handler formats with juniper-logging's text formatter, and decorates only on a terminal.
        console_handlers = [h for h in logging.getLogger().handlers if isinstance(h, StdoutHandler)]
        assert len(console_handlers) == 1
        for handler in console_handlers:
            assert isinstance(handler.formatter, TextFormatter)
            assert handler.decorate is True

    def test_console_colored_true(self, tmp_log_dir, fresh_logger_name, monkeypatch):
        """Should colour the level name when the console is a terminal."""
        terminal = _Tty()
        logger = CascorLogger(fresh_logger_name)
        with monkeypatch.context() as patched:
            patched.setattr(sys, "stdout", terminal)
            logger.info("Test message with color")

        # Verify logger works
        assert logger is not None
        assert "[\033[32mINFO\033[0m] Test message with color" in _line(terminal.getvalue(), "Test message with color")
        assert "\033" not in _log_text()


class TestFileHandlerDisabled:
    """Test the two ways a sink is absent: 12-factor mode has no file, custom mode can drop the console."""

    def test_file_handler_disabled(self, tmp_log_dir, fresh_logger_name, capsys):
        """Should open no file in 12-factor mode: every record is one stdout line (LR-02)."""
        CascorLogger.set_mode("12factor")
        before = set(Path(tmp_log_dir).glob("*"))
        logger = CascorLogger(fresh_logger_name)
        logger.info("Test message - file handler disabled\nsecond line")

        # No log file should be created, and the class reports none
        assert set(Path(tmp_log_dir).glob("*")) == before
        assert CascorLogger.log_file() is None

        # Check that no file handler was added, on the logger or on the root (pytest's own report handler writes os.devnull)
        handlers = logger.logger.handlers + logging.getLogger().handlers
        file_handlers = [h for h in handlers if isinstance(h, BestEffortFileHandler) or (isinstance(h, logging.FileHandler) and h.baseFilename != os.devnull)]
        assert len(file_handlers) == 0

        captured = capsys.readouterr()
        lines = [line for line in captured.out.splitlines() if "file handler disabled" in line]
        assert len(lines) == 1 and "second line" in lines[0]
        assert "file handler disabled" not in captured.err

    def test_console_disabled_file_enabled(self, tmp_log_dir, fresh_logger_name, capsys):
        """Should write only the file when custom mode's console is off."""
        CascorLogger.set_console(False)
        logger = CascorLogger(fresh_logger_name)
        logger.info("Test message - console disabled")

        # Log file should be created
        log_file = CascorLogger.log_file()
        assert log_file.exists()
        assert "Test message - console disabled" in _log_text()
        captured = capsys.readouterr()
        assert "console disabled" not in captured.out + captured.err


class TestLogPathIsFile:
    """Test the log directory: one that cannot be made never raises, and a missing one is created."""

    def test_log_dir_is_file_gets_unlinked(self, tmp_path, fresh_logger_name, canopy_log_dir, capsys):
        """A file where the log directory should be is left alone, and the records go to the console instead.

        The logger used to unlink such a file and make a directory in its place. It now never deletes what it did not
        write: the failure is said once on stderr, the record still reaches the console, and the caller continues
        (LR-42).
        """
        # Create a file where the log directory should be
        fake_log_dir = tmp_path / "logs-is-a-file"
        fake_log_dir.write_text("This is a file, not a directory")
        assert fake_log_dir.is_file()

        CascorLogger.set_dir(fake_log_dir)
        logger = CascorLogger(fresh_logger_name)
        logger.info("Test with a file where the directory should be")
        logger.info("Second record")

        # The path is still the file it was
        assert fake_log_dir.is_file()
        assert fake_log_dir.read_text() == "This is a file, not a directory"

        captured = capsys.readouterr()
        assert captured.err.count("juniper-logging: cannot write") == 1
        assert "Test with a file where the directory should be" in captured.out
        assert "Second record" in captured.out

    def test_log_dir_nested_creation(self, tmp_path, fresh_logger_name, canopy_log_dir):
        """Should create nested directories for log path."""
        nested_log_dir = tmp_path / "deep" / "nested" / "logs"

        CascorLogger.set_dir(nested_log_dir)
        logger = CascorLogger(fresh_logger_name)
        logger.info("Test nested directory creation")

        assert nested_log_dir.is_dir()
        log_file = CascorLogger.log_file()
        assert log_file.parent == nested_log_dir.resolve()
        assert log_file.exists()


class TestVerboseLogging:
    """Test verbose() logging method.

    Fixed Bug (Epic 3.6 CQ-001): The verbose() method in logger.py previously used
    logging.VERBOSE which doesn't exist in standard Python logging. Fixed to use
    self.VERBOSE_LEVEL, matching the pattern used by the trace() method.
    """

    def test_verbose_logging(self, tmp_log_dir, fresh_logger_name):
        """Test verbose logging works with VERBOSE_LEVEL class constant."""
        CascorLogger.set_level("VERBOSE")
        logger = CascorLogger(fresh_logger_name)

        # Ensure VERBOSE level is registered with correct name
        assert logging.getLevelName("VERBOSE") == CascorLogger.VERBOSE_LEVEL

        logger.verbose("Test verbose message")
        assert "[VERBOSE] Test verbose message" in _log_text()

    def test_verbose_with_context(self, tmp_log_dir, fresh_logger_name, caplog):
        """Test verbose logging with context data."""
        CascorLogger.set_level("VERBOSE")
        logger = CascorLogger(fresh_logger_name)

        logger.verbose("Verbose with context", key="value", count=42)
        record = [record for record in caplog.records if record.name == fresh_logger_name][-1]
        assert record.levelno == CascorLogger.VERBOSE_LEVEL
        assert record.context_data == {"key": "value", "count": 42}


class TestLoggingConfigLoadBranches:
    """Test LoggingConfig._load_config branches."""

    def test_missing_config_file_returns_default(self, tmp_path):
        """Should return a config that sets nothing when the file doesn't exist."""
        nonexistent_path = tmp_path / "nonexistent_config.yaml"
        config = LoggingConfig(config_path=str(nonexistent_path))

        # Should have the default structure: a logging section with no parameter in it
        assert "logging" in config.config
        assert config.config["logging"] == {}
        assert config.get_logger_config() == {}

    def test_invalid_yaml_returns_default(self, tmp_path):
        """Should return default config when YAML is invalid."""
        invalid_yaml = tmp_path / "invalid_config.yaml"
        # Write invalid YAML content
        invalid_yaml.write_text("this: is: not: valid: yaml: [[[")

        config = LoggingConfig(config_path=str(invalid_yaml))

        # Should fall back to default config
        assert "logging" in config.config
        assert config.get_logger_config() == {}

    def test_yaml_with_logging_section_env_override(self, tmp_path, monkeypatch):
        """The environment outranks the file's logging section, and the two per-handler variables are no longer read.

        ``CASCOR_CONSOLE_LOG_LEVEL`` and ``CASCOR_FILE_LOG_LEVEL`` used to rewrite the loaded section. A sink has no
        level of its own now (both modes deliver the same records), so they change nothing; the level variable is
        ``JUNIPER_CANOPY_LOG_LEVEL``, which the resolver ranks above the file.
        """
        valid_yaml = _write_config(tmp_path / "valid_config.yaml", {"level": "WARNING", "format": "text"})

        # Set the removed per-handler variables: neither is applied
        monkeypatch.setenv("CASCOR_CONSOLE_LOG_LEVEL", "WARNING")
        monkeypatch.setenv("CASCOR_FILE_LOG_LEVEL", "ERROR")

        config = LoggingConfig(config_path=valid_yaml)
        assert config.config["logging"] == {"level": "WARNING", "format": "text"}
        assert config.get_logger_config() == {"level": "WARNING", "format": "text"}

        monkeypatch.setattr(CascorLogger, "_config_path", valid_yaml)
        monkeypatch.delenv("JUNIPER_CANOPY_LOG_LEVEL", raising=False)
        monkeypatch.delenv("JUNIPER_LOG_LEVEL", raising=False)
        try:
            assert CascorLogger.configure().resolutions["level"].layer == "app_config"
            assert CascorLogger.get_level() == "WARNING"

            # The environment variable outranks the YAML value
            monkeypatch.setenv("JUNIPER_CANOPY_LOG_LEVEL", "ERROR")
            assert CascorLogger.configure().resolutions["level"].layer == "app_env"
            assert CascorLogger.get_level() == "ERROR"
        finally:
            monkeypatch.undo()
            CascorLogger.configure()

    def test_yaml_without_logging_section_no_env_override(self, tmp_path, monkeypatch):
        """Should not crash when logging section is missing from YAML."""
        valid_yaml = tmp_path / "valid_no_logging.yaml"

        # Create valid YAML without logging section
        yaml_content = {
            "other_section": {
                "key": "value",
            }
        }
        with open(valid_yaml, "w") as f:
            yaml.safe_dump(yaml_content, f)

        monkeypatch.setenv("CASCOR_CONSOLE_LOG_LEVEL", "WARNING")

        config = LoggingConfig(config_path=str(valid_yaml))

        # Should return the original config without logging section, and so no parameter
        assert "logging" not in config.config or config.config.get("logging") is None
        assert config.get_logger_config() == {}

    def test_yaml_exception_during_load(self, tmp_path):
        """Should return default when yaml.safe_load raises exception."""
        config_file = tmp_path / "config.yaml"
        # Write content that yaml can't parse
        config_file.write_bytes(b"\x00\x01\x02invalid binary")

        config = LoggingConfig(config_path=str(config_file))

        # Should fall back to default
        assert "logging" in config.config

    def test_empty_yaml_file(self, tmp_path):
        """Empty YAML file should fall back to defaults.

        Fixed Bug (Epic 3.6 CQ-001): LoggingConfig._load_config now handles the case
        when yaml.safe_load returns None for an empty file by falling back to defaults.
        """
        empty_yaml = tmp_path / "empty.yaml"
        empty_yaml.write_text("")

        config = LoggingConfig(config_path=str(empty_yaml))
        assert config.config is not None  # Should have default config
        assert config.get_logger_config() == {}


class TestGetLoggerConfig:
    """Test LoggingConfig.get_logger_config for various categories."""

    def test_get_logger_config_training(self, tmp_path):
        """Should give the training category the file's parameters: a per-category block is not one of them."""
        config_file = _write_config(tmp_path / "config.yaml", {"level": "INFO", "console": False, "categories": {"training": {"level": "DEBUG"}}})

        logging_config = LoggingConfig(config_path=config_file)
        config = logging_config.get_logger_config("training")

        # The family has one configured level; the category block is ignored
        assert config["level"] == "INFO"
        assert config["console"] is False
        assert "categories" not in config

    def test_get_logger_config_unknown_category(self, tmp_path):
        """Should return the same parameters for an unknown category."""
        config_file = _write_config(tmp_path / "config.yaml", {"level": "INFO", "mode": "12factor"})

        logging_config = LoggingConfig(config_path=config_file)
        config = logging_config.get_logger_config("unknown_category")

        # Should return base config values
        assert config["level"] == "INFO"
        assert config["mode"] == "12factor"

    def test_get_logger_config_with_all_sections(self, tmp_path):
        """Should return each of the six parameters the file sets, and none it does not."""
        section = {"level": "DEBUG", "mode": "custom", "format": "json", "console": True, "dir": str(tmp_path / "logs"), "file": "canopy-test.{pid}.log"}
        config = LoggingConfig(config_path=_write_config(tmp_path / "all.yaml", section)).get_logger_config("any")
        assert config == section

        # The shape this file had before the family moved to juniper-logging sets nothing: its values are mappings.
        old_shape = {"global": {"log_directory": "logs/"}, "console": {"enabled": True, "level": "INFO"}, "file": {"enabled": True, "level": "DEBUG"}}
        assert LoggingConfig(config_path=_write_config(tmp_path / "old.yaml", old_shape)).get_logger_config("any") == {}
        assert LoggingConfig(config_path=str(tmp_path / "missing.yaml")).get_logger_config("any") == {}


class TestBothHandlersDisabled:
    """Test the edge case the old configuration allowed: both handlers disabled."""

    def test_both_handlers_disabled(self, tmp_log_dir, fresh_logger_name, capsys):
        """A record always has a sink: with custom mode's console off it is in the file, and nowhere on the console."""
        CascorLogger.set_console(False)
        logger = CascorLogger(fresh_logger_name)

        # The logger has no handler of its own; the process's sinks are on the root
        assert logger is not None
        assert logger.logger.handlers == []
        logger.info("This appears in the file only")
        assert "This appears in the file only" in _log_text()
        captured = capsys.readouterr()
        assert "This appears in the file only" not in captured.out + captured.err

        # 12-factor mode has no switch for stdout at all
        CascorLogger.set_mode("12factor")
        logger.info("This appears on stdout")
        assert "This appears on stdout" in capsys.readouterr().out


class TestPerformanceLoggerExceptionBranch:
    """Test PerformanceLogger.log_memory_usage exception handling."""

    def test_log_memory_usage_with_psutil_exception(self, tmp_log_dir, fresh_logger_name):
        """Should handle psutil.Process() failure gracefully."""
        from unittest.mock import patch

        from logger.logger import PerformanceLogger

        logger = CascorLogger(fresh_logger_name)
        perf_logger = PerformanceLogger(logger)

        # Mock psutil.Process to raise an exception
        with patch("logger.logger.psutil.Process") as mock_process:
            mock_process.side_effect = OSError("No such process")

            # This should not raise, but log a warning instead
            perf_logger.log_memory_usage("test_component")

        # Verify the log file exists (warning was written)
        log_file = CascorLogger.log_file()
        assert log_file.exists()
        assert "[WARNING] Failed to get memory usage for test_component" in _log_text()


class TestCustomFormatStrings:
    """Test the line shape, which is no longer configurable: every sink writes juniper-logging's line (LR-03)."""

    def test_custom_console_format(self, tmp_log_dir, fresh_logger_name, capsys):
        """The console, the file and 12-factor stdout carry the same fields in the same order."""
        logger = CascorLogger(fresh_logger_name)
        logger.info("Test custom format")
        console_line = _line(capsys.readouterr().out, "Test custom format")
        file_line = _line(_log_text(), "Test custom format")

        CascorLogger.set_mode("12factor")
        logger.info("Test custom format")
        stdout_line = _line(capsys.readouterr().out, "Test custom format")

        shape = re.compile(r"^\[test_logger_coverage_95\.py: test_custom_console_format:\d+\] \(\S+Z\) \[INFO\] Test custom format$")
        for line in (console_line, file_line, stdout_line):
            assert shape.match(line), line
            assert "\033" not in line
        assert console_line == file_line

        # No handler holds a format string of its own
        for handler in logging.getLogger().handlers:
            if isinstance(handler, (StdoutHandler, BestEffortFileHandler)):
                assert isinstance(handler.formatter, TextFormatter)

    def test_custom_date_format(self, tmp_path, fresh_logger_name, canopy_log_dir, monkeypatch):
        """The timestamp is ISO 8601 UTC with milliseconds, whatever date format a config names."""
        config_file = _write_config(tmp_path / "dated.yaml", {"date_format": "%d/%m/%Y", "global": {"date_format": "%d/%m/%Y"}})
        monkeypatch.setattr(CascorLogger, "_config_path", config_file)
        assert LoggingConfig(config_path=config_file).get_logger_config() == {}
        CascorLogger.configure()

        logger = CascorLogger(fresh_logger_name)
        logger.info("Test custom date")

        line = _line(_log_text(), "Test custom date")
        assert ISO_UTC.search(line), line
        assert not re.search(r"\d{2}/\d{2}/\d{4}", line)
