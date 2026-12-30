#!/usr/bin/env python
#####################################################################################################################################################################################################
# Project:       Juniper
# Prototype:     Monitoring and Diagnostic Frontend for Cascade Correlation Neural Network
# File Name:     logger.py
# Author:        Paul Calnon
# Version:       0.1.4 (0.7.3)
#
# Date:          2025-10-11
# Last Modified: 2026-12-30
#
# License:       MIT License
# Copyright:     Copyright (c) 2024-2025 Paul Calnon
#
# Description:
#
#####################################################################################################################################################################################################
# TODO :
#
#
#####################################################################################################################################################################################################
# Notes:
#
#
#     Juniper Canopy Logging Framework Implementation
#
#     The canopy logger family (system, training, ui and custom loggers), built on juniper-logging:
#     one level table, the custom and 12-factor modes, the shared text line and JSON keys, and one
#     set of sinks per process. The family's loggers own no handlers and open no file; the process's
#     sinks are installed on the root logger the first time a setting is used.
#
#####################################################################################################################################################################################################
# References:
#
#####################################################################################################################################################################################################
# TODO :
#
#####################################################################################################################################################################################################
# COMPLETED:
#
#####################################################################################################################################################################################################
import logging
import os
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Union

import psutil
import yaml
from juniper_logging import AUDIT, CRITICAL, DEBUG, ERROR, FATAL, INFO, STATUS, TRACE, VERBOSE, WARNING, LoggingSetup
from juniper_logging import configure as _configure_juniper_logging
from juniper_logging import level_name, level_number
from juniper_logging.configure import PARAMS
from juniper_logging.sinks import default_log_dir
from juniper_observability import JuniperJsonFormatter

# The application in the environment variable names: JUNIPER_CANOPY_LOG_LEVEL, _MODE, _FORMAT, _CONSOLE, _DIR, _FILE.
APP = "canopy"
# The service in a JSON record, and the directory under the per-user log root (``$XDG_STATE_HOME/juniper/<SERVICE>/logs``).
SERVICE = "juniper-canopy"
# Canopy's constant for the file name (LR-31's application-constant layer): one file per process (LR-43).
LOG_FILE_NAME = "juniper_canopy.{pid}.log"
# Older names for two of the variables, read with a DeprecationWarning only when the canonical name is unset (LR-34).
LEGACY_ENV = {"level": ("CASCOR_LOG_LEVEL",), "format": ("CANOPY_LOG_FORMAT",)}
# The application config whose ``logging`` section is LR-31's application-config layer: the file ConfigManager reads.
# An installed copy has no ``conf/`` beside it, and then the layer is unset.
DEFAULT_CONFIG_PATH = str(Path(__file__).resolve().parents[2] / "conf" / "app_config.yaml")


@dataclass
class LogContext:
    """Context information for log entries."""

    timestamp: datetime
    level: str
    logger_name: str
    function_name: str
    line_number: int
    message: str
    context_data: Dict[str, Any]


@dataclass
class Alert:
    """Alert information structure."""

    id: str
    title: str
    severity: str
    details: Dict[str, Any]
    timestamp: datetime


class JsonFormatter(JuniperJsonFormatter):
    """juniper-observability's JSON formatter plus ``context_data``.

    The keys are the ones every Juniper service writes (LR-51). ``context_data`` holds the keyword arguments a family
    logger was called with, and is present only when there are any.
    """

    def __init__(self, service: str = SERVICE, *, channel: Optional[str] = None) -> None:
        super().__init__(service, channel=channel)

    def fields(self, record: logging.LogRecord) -> Dict[str, Any]:
        entry: Dict[str, Any] = super().fields(record)
        if context := getattr(record, "context_data", None):
            entry["context_data"] = context
        return entry


class LoggingConfig:
    """Reads the ``logging`` section of canopy's application config: LR-31's application-config layer.

    The section is a flat mapping of juniper-logging's parameters (``level``, ``mode``, ``format``, ``console``,
    ``dir``, ``file``). A key it does not set falls through to the constants; every environment variable outranks it.
    """

    def __init__(self, config_path: str = DEFAULT_CONFIG_PATH):
        self.config_path = config_path
        self.config = self._load_config()

    def _load_config(self) -> Dict:
        """Load the file; a missing, unreadable or empty one sets nothing."""
        if not os.path.exists(self.config_path):
            return self._get_default_config()

        try:
            with open(self.config_path, "r") as f:
                config: dict = yaml.safe_load(f)
        except Exception:
            # Fallback to default config if YAML is invalid
            return self._get_default_config()

        # Handle empty YAML file (yaml.safe_load returns None)
        if not config or not isinstance(config, dict):
            return self._get_default_config()

        return config

    def _get_default_config(self) -> Dict:
        """The configuration of a file that sets nothing."""
        return {"logging": {}}

    def get_logger_config(self, category: str = "") -> Dict[str, Any]:
        """The logging parameters the file sets.

        The family has one configured level, so every ``category`` gets the same mapping; keys that are not
        juniper-logging parameters, and values that are not a word or a number, are left out.
        """
        section = self.config.get("logging")
        if not isinstance(section, Mapping):
            return {}
        return {param: section[param] for param in PARAMS if isinstance(section.get(param), (str, int, bool))}


class CascorLogger:
    """
    A named logger of the canopy family.

    It owns no handler and opens no file. Its records go to the process's sinks, which ``configure`` installs on the
    root logger the first time a record is logged or a setting is read: in 12-factor mode stdout, in custom mode the
    process's own file and the console. The class setters and getters hold the six settings (LR-20); the level a
    logger filters at is the stdlib logger's, which the guard and the emit path both read (LR-22).
    """

    # juniper-logging's level table (LR-10). FATAL is 60, above stdlib's ``logging.FATAL`` alias for CRITICAL (50):
    # fatal() callers are expected to abort the process, critical() callers may continue.
    TRACE_LEVEL = TRACE
    VERBOSE_LEVEL = VERBOSE
    DEBUG_LEVEL = DEBUG
    INFO_LEVEL = INFO
    STATUS_LEVEL = STATUS
    AUDIT_LEVEL = AUDIT
    WARNING_LEVEL = WARNING
    ERROR_LEVEL = ERROR
    CRITICAL_LEVEL = CRITICAL
    FATAL_LEVEL = FATAL

    # The state below belongs to the family: every method reads and writes it on CascorLogger, never on a subclass.
    # What a class setter set: LR-31's class layer, above every environment variable.
    _class_settings: Dict[str, Any] = {}
    # A project-wide logging config, as a mapping of parameter to value (LR-31 layer 6). Canopy reads no such file
    # itself; a host that has one sets this mapping.
    _project_config_settings: Dict[str, Any] = {}
    # The application config file (LR-31 layer 5).
    _config_path: str = DEFAULT_CONFIG_PATH
    # What ``configure`` last decided, or None before the first use.
    _setup: Optional[LoggingSetup] = None
    # Set when the first-use setup refused a setting, so it is said once and not retried on every record.
    _setup_failed: bool = False

    def __init__(self, name: str, level: Union[str, int, None] = None):
        self.name = name
        self.logger = logging.getLogger(name)
        self._context: Dict[str, Any] = {}
        if level is not None:
            self.level = level

    ####################################################################################################################
    # The class settings (LR-20): a setter and a getter for each of the six parameters
    ####################################################################################################################
    @classmethod
    def configure(cls) -> LoggingSetup:
        """Resolve the six settings through LR-31's layers now, and install the process's sinks on the root logger.

        An unknown value raises ``ValueError`` naming the variable, file or setter that holds it. Calling it again
        re-reads the environment and the application config, and replaces the sinks it installed.
        """
        setup = _configure_juniper_logging(
            APP,
            class_settings=CascorLogger._class_settings,
            app_config=LoggingConfig(CascorLogger._config_path).get_logger_config(),
            project_config=CascorLogger._project_config_settings or None,
            app_constants={"dir": default_log_dir(SERVICE), "file": LOG_FILE_NAME},
            legacy_env=LEGACY_ENV,
            json_formatter=JsonFormatter,
        )
        CascorLogger._setup = setup
        CascorLogger._setup_failed = False
        return setup

    @classmethod
    def _ensure(cls) -> Optional[LoggingSetup]:
        """The current setup, made on first use. A record must never fail its caller, so a refused setting is said once on stderr."""
        if CascorLogger._setup is None and not CascorLogger._setup_failed:
            try:
                cls.configure()
            except ValueError as exc:
                CascorLogger._setup_failed = True
                sys.stderr.write(f"juniper-canopy logging is not set up: {exc}\n")
        return CascorLogger._setup

    @classmethod
    def _set(cls, param: str, value: Any) -> None:
        previous = CascorLogger._class_settings.get(param)
        if value is None:
            CascorLogger._class_settings.pop(param, None)
        else:
            CascorLogger._class_settings[param] = value
        try:
            cls.configure()
        except ValueError:
            if previous is None:
                CascorLogger._class_settings.pop(param, None)
            else:
                CascorLogger._class_settings[param] = previous
            raise

    @classmethod
    def _get(cls, param: str) -> Any:
        setup = CascorLogger._setup or cls.configure()
        return setup.resolutions[param].value

    @classmethod
    def set_level(cls, level: Union[str, int, None]) -> None:
        """Set the level every logger without its own filters at; ``None`` clears the class setting."""
        cls._set("level", level)

    @classmethod
    def get_level(cls) -> str:
        return str(level_name(cls._get("level")))

    @classmethod
    def set_mode(cls, mode: Optional[str]) -> None:
        """``custom`` (the process's file and the console) or ``12factor`` (stdout, no file)."""
        cls._set("mode", mode)

    @classmethod
    def get_mode(cls) -> str:
        return str(cls._get("mode"))

    @classmethod
    def set_format(cls, log_format: Optional[str]) -> None:
        """``text`` or ``json``, in either mode."""
        cls._set("format", log_format)

    @classmethod
    def get_format(cls) -> str:
        return str(cls._get("format"))

    @classmethod
    def set_console(cls, console: Union[bool, str, None]) -> None:
        """Whether custom mode also writes the console."""
        cls._set("console", console)

    @classmethod
    def get_console(cls) -> bool:
        return bool(cls._get("console"))

    @classmethod
    def set_dir(cls, directory: Union[str, Path, None]) -> None:
        """Custom mode's directory."""
        cls._set("dir", None if directory is None else str(directory))

    @classmethod
    def get_dir(cls) -> Path:
        return Path(cls._get("dir"))

    @classmethod
    def set_file(cls, file_name: Optional[str]) -> None:
        """Custom mode's file name; it must contain ``{pid}``."""
        cls._set("file", file_name)

    @classmethod
    def get_file(cls) -> str:
        return str(cls._get("file"))

    @classmethod
    def log_file(cls) -> Optional[Path]:
        """The file this process writes in custom mode, or ``None`` in 12-factor mode."""
        setup = CascorLogger._setup or cls.configure()
        file: Optional[Path] = setup.file
        return file

    ####################################################################################################################
    # This logger's own level: LR-31's object layer, above the class setting
    ####################################################################################################################
    @property
    def level(self) -> str:
        """The name of the level this logger filters at now."""
        self._ensure()
        return str(level_name(self.logger.getEffectiveLevel()))

    @level.setter
    def level(self, value: Union[str, int, None]) -> None:
        self.logger.setLevel(logging.NOTSET if value is None else level_number(value))

    ####################################################################################################################
    # Emit
    ####################################################################################################################
    def _log_with_context(self, level: int, message: str, *args, **kwargs):
        """Log through the stdlib logger, with the keyword arguments as the record's ``context_data``.

        ``*args`` are the stdlib-style arguments of ``message`` (PERF-CN-02): the record is not built when the level
        is filtered, and the message is interpolated only when a handler writes it. The record names the caller of
        the public method (LR-52); a helper that logs on its caller's behalf passes ``_depth=1``.
        """
        self._ensure()
        if not self.logger.isEnabledFor(level):
            return
        depth = kwargs.pop("_depth", 0)
        context = {**self._context, **kwargs}
        self.logger.log(level, message, *args, extra={"context_data": context}, stacklevel=3 + depth)

    def fatal(self, message: str, *args, **kwargs):
        """Log fatal errors causing immediate termination."""
        self._log_with_context(self.FATAL_LEVEL, message, *args, **kwargs)

    def critical(self, message: str, *args, **kwargs):
        """Log critical system failures."""
        self._log_with_context(self.CRITICAL_LEVEL, message, *args, **kwargs)

    def error(self, message: str, *args, exception: Optional[Exception] = None, **kwargs):
        """Log recoverable errors with optional exception details."""
        if exception:
            kwargs["exception_type"] = type(exception).__name__
            kwargs["exception_message"] = str(exception)
        self._log_with_context(self.ERROR_LEVEL, message, *args, **kwargs)

    def warning(self, message: str, *args, **kwargs):
        """Log warnings and potential issues."""
        self._log_with_context(self.WARNING_LEVEL, message, *args, **kwargs)

    def status(self, message: str, *args, **kwargs):
        """Log the state of a run: more than progress, less than a warning."""
        self._log_with_context(self.STATUS_LEVEL, message, *args, **kwargs)

    def info(self, message: str, *args, **kwargs):
        """Log general information and progress updates."""
        self._log_with_context(self.INFO_LEVEL, message, *args, **kwargs)

    def debug(self, message: str, *args, **kwargs):
        """Log debugging information."""
        self._log_with_context(self.DEBUG_LEVEL, message, *args, **kwargs)

    def verbose(self, message: str, *args, **kwargs):
        """Log detailed debugging information."""
        self._log_with_context(self.VERBOSE_LEVEL, message, *args, **kwargs)

    def trace(self, message: str, *args, **kwargs):
        """Log detailed tracing information."""
        self._log_with_context(self.TRACE_LEVEL, message, *args, **kwargs)

    @contextmanager
    def context(self, **context_data):
        """Context manager for adding context to log entries."""
        previous = self._context
        self._context = previous | context_data
        try:
            yield self
        finally:
            self._context = previous


def configure_logging(log_level: Optional[str] = None, log_format: Optional[str] = None) -> LoggingSetup:
    """Set up the process's logging at startup, and return what was decided.

    ``log_level`` and ``log_format`` are what ``Settings`` read for ``JUNIPER_CANOPY_LOG_LEVEL`` and
    ``JUNIPER_CANOPY_LOG_FORMAT``: the process environment, then ``.env``, then the legacy name. They are the
    application-environment layer, so a value the process environment does not already hold is exported under the
    canonical name, where the resolver reads it: below a class setter, above ``JUNIPER_LOG_*`` and the config.
    """
    for param, value in (("LEVEL", log_level), ("FORMAT", log_format)):
        name = f"JUNIPER_{APP.upper()}_LOG_{param}"
        if value and not os.environ.get(name):
            os.environ[name] = str(value)
    return CascorLogger.configure()


class TrainingLogger(CascorLogger):
    """Specialized logger for training events and metrics."""

    def __init__(self, **kwargs):
        super().__init__(name="training", **kwargs)

    def log_epoch_start(self, epoch: int, total_epochs: int):
        """Log training epoch initiation."""
        self.info(f"Starting epoch {epoch}/{total_epochs}", epoch=epoch, total_epochs=total_epochs, event_type="epoch_start", _depth=1)

    def log_epoch_metrics(self, epoch: int, metrics: Dict[str, float]):
        """Log training metrics for completed epoch."""
        metrics_str = ", ".join([f"{k}: {v:.4f}" for k, v in metrics.items()])
        self.info(f"Epoch {epoch} completed - {metrics_str}", epoch=epoch, metrics=metrics, event_type="epoch_complete", _depth=1)

    def log_cascade_event(self, event_type: str, details: Dict):
        """Log cascade correlation specific events."""
        self.info(f"Cascade event: {event_type}", cascade_event_type=event_type, details=details, event_type="cascade_event", _depth=1)

    def log_network_topology_change(self, old_structure: Dict, new_structure: Dict):
        """Log changes in network topology."""
        self.info(
            "Network topology changed",
            old_structure=old_structure,
            new_structure=new_structure,
            event_type="topology_change",
            _depth=1,
        )


class UILogger(CascorLogger):
    """Logger for user interface interactions and events."""

    def __init__(self, **kwargs):
        super().__init__(name="ui", **kwargs)

    def log_user_action(self, action: str, component: str, details: Optional[Dict] = None):
        """Log user interface interactions."""
        self.info(
            f"User action: {action} on {component}",
            action=action,
            component=component,
            details=details or {},
            event_type="user_action",
            _depth=1,
        )

    def log_configuration_change(self, parameter: str, old_value: Any, new_value: Any):
        """Log configuration parameter changes."""
        self.info(
            f"Configuration changed: {parameter} = {old_value} → {new_value}",
            parameter=parameter,
            old_value=old_value,
            new_value=new_value,
            event_type="config_change",
            _depth=1,
        )

    def log_visualization_update(self, component: str, update_type: str):
        """Log visualization component updates."""
        self.debug(
            f"Visualization update: {component} - {update_type}",
            component=component,
            update_type=update_type,
            event_type="viz_update",
            _depth=1,
        )


class SystemLogger(CascorLogger):
    """Logger for system-level events and performance metrics."""

    def __init__(self, **kwargs):
        super().__init__(name="system", **kwargs)

    def log_startup_sequence(self, components: List[str]):
        """Log application startup sequence."""
        self.info(f"Application startup - Components: {', '.join(components)}", components=components, event_type="startup", _depth=1)

    def log_performance_metrics(self, component: str, metrics: Dict[str, float]):
        """Log performance timing and resource usage."""
        self.debug(f"Performance metrics for {component}", component=component, metrics=metrics, event_type="performance", _depth=1)

    def log_websocket_connection(self, client_id: str, event_type: str):
        """Log WebSocket connection events."""
        self.info(
            f"WebSocket {event_type}: {client_id}",
            client_id=client_id,
            connection_event=event_type,
            event_type="websocket",
            _depth=1,
        )

    def log_system_resource_usage(self, cpu_percent: float, memory_mb: float):
        """Log system resource utilization."""
        self.debug(
            f"System resources - CPU: {cpu_percent:.1f}%, Memory: {memory_mb:.1f}MB",
            cpu_percent=cpu_percent,
            memory_mb=memory_mb,
            event_type="resource_usage",
            _depth=1,
        )


class PerformanceLogger(CascorLogger):
    """Specialized logger for performance monitoring."""

    def __init__(self, base_logger: CascorLogger):
        # The same named logger as the one it times for, so the methods it inherits work too.
        super().__init__(base_logger.name)
        self.base_logger = base_logger

    @contextmanager
    def time_operation(self, operation_name: str):
        """Context manager for timing operations."""
        start_time = time.perf_counter()
        self.base_logger.trace(f"Starting operation: {operation_name}")

        try:
            yield
            duration_ms = (time.perf_counter() - start_time) * 1000
            self.base_logger.debug(
                f"Operation completed: {operation_name} ({duration_ms:.2f}ms)",
                operation=operation_name,
                duration_ms=duration_ms,
                status="success",
            )
        except Exception as e:
            duration_ms = (time.perf_counter() - start_time) * 1000
            self.base_logger.error(
                f"Operation failed: {operation_name} ({duration_ms:.2f}ms)",
                operation=operation_name,
                duration_ms=duration_ms,
                status="error",
                exception=e,
            )
            raise

    def log_memory_usage(self, component: str):
        """Log current memory usage for component."""
        try:
            process = psutil.Process()
            memory_mb = process.memory_info().rss / 1024 / 1024

            self.base_logger.debug(
                f"Memory usage - {component}: {memory_mb:.2f} MB",
                component=component,
                memory_mb=memory_mb,
                memory_type="rss",
                _depth=1,
            )
        except Exception as e:
            self.base_logger.warning(f"Failed to get memory usage for {component}", component=component, exception=e, _depth=1)


class LoggerFactory:
    """Factory for the family's loggers, and the holder of the application config they resolve from."""

    def __init__(self, config_path: Optional[str] = None):
        if config_path is not None:
            CascorLogger._config_path = config_path
        self.config_manager = LoggingConfig(CascorLogger._config_path)

    def get_training_logger(self) -> TrainingLogger:
        """Get the training logger."""
        return TrainingLogger()

    def get_ui_logger(self) -> UILogger:
        """Get the UI logger."""
        return UILogger()

    def get_system_logger(self) -> SystemLogger:
        """Get the system logger."""
        return SystemLogger()

    def get_custom_logger(self, name: str, **kwargs) -> CascorLogger:
        """Get a logger of another name; ``level`` gives it a level of its own."""
        return CascorLogger(name=name, level=kwargs.get("level"))


# Global logger factory instance. It reads the application config; it opens no log file.
logger_factory = LoggerFactory()

# Cached logger wrapper instances — avoids creating new wrappers on every call
_cached_loggers: Dict[str, CascorLogger] = {}


# Convenience functions for getting common loggers
def get_training_logger() -> TrainingLogger:
    """Get the training logger instance (cached)."""
    if "training" not in _cached_loggers:
        _cached_loggers["training"] = logger_factory.get_training_logger()
    return _cached_loggers["training"]


def get_ui_logger() -> UILogger:
    """Get the UI logger instance (cached)."""
    if "ui" not in _cached_loggers:
        _cached_loggers["ui"] = logger_factory.get_ui_logger()
    return _cached_loggers["ui"]


def get_system_logger() -> SystemLogger:
    """Get the system logger instance (cached)."""
    if "system" not in _cached_loggers:
        _cached_loggers["system"] = logger_factory.get_system_logger()
    return _cached_loggers["system"]


def get_logger(name: str, **kwargs) -> CascorLogger:
    """Get a custom logger instance (cached by name)."""
    if name not in _cached_loggers:
        _cached_loggers[name] = logger_factory.get_custom_logger(name, **kwargs)
    return _cached_loggers[name]
