#!/usr/bin/env python
#####################################################################################################################################################################################################
# Project:       Juniper
# Sub-Project:   JuniperCanopy
# Application:   juniper_canopy
# Purpose:       Redis Client Wrapper for Optional Caching Integration
#
# Author:        Paul Calnon
# Version:       0.1.0
# File Name:     redis_client.py
# File Path:     <Project>/<Sub-Project>/<Application>/src/backend/
#
# Created Date:  2026-01-09
# Last Modified: 2026-12-31
#
# License:       MIT License
# Copyright:     Copyright (c) 2024,2025,2026 Paul Calnon
#
# Description:
#    This file contains the Redis client wrapper for optional caching integration.
#    Redis is an OPTIONAL dependency - the application operates normally without it.
#    Provides graceful degradation with DISABLED/UNAVAILABLE status when Redis
#    is not available or not configured.
#
#####################################################################################################################################################################################################
# Notes:
#
# Redis Client Wrapper
#
# Provides:
# - Optional Redis integration (fails soft if library not installed)
# - Demo mode support for development without real Redis connection
# - Standardized status and metrics responses for REST endpoints
# - Configuration via ConfigManager (backend.cache), and three environment variables:
#   REDIS_URL (redis:// or rediss://), REDIS_PASSWORD_FILE (or REDIS_PASSWORD), used when
#   the URL has no password, and REDIS_CA_FILE, the CA that signed a rediss:// server's
#   certificate. Certificate checks cannot be turned off.
#
# Status Semantics:
# - DISABLED: Feature disabled by config or missing redis-py driver
# - UNAVAILABLE: Enabled but can't connect to Redis server
# - UP: Live connection is healthy
# - DOWN: Live connection was established but is now failing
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
import threading
import time
from datetime import UTC, datetime
from typing import Any, Dict, Optional

from canopy_constants import BackendConstants
from outbound_errors import outbound_error_text
from secrets_util import resolve_secret_detail

# Optional redis import - fail soft if not installed
try:
    import redis
    import redis.asyncio
    from redis.asyncio.retry import Retry
    from redis.backoff import NoBackoff
    from redis.connection import SSLConnection, parse_url
    from redis.exceptions import ConnectionError as RedisConnectionError
    from redis.exceptions import TimeoutError as RedisTimeoutError

    REDIS_AVAILABLE = True
except ImportError:
    redis = None
    SSLConnection = None
    parse_url = None

    class _RedisSentinelError(Exception):
        """Sentinel exception that is never raised -- used when redis-py is not installed."""

    RedisConnectionError = _RedisSentinelError
    RedisTimeoutError = _RedisSentinelError
    REDIS_AVAILABLE = False


class RedisClient:
    """
    Redis client wrapper with optional integration and demo mode support.

    Provides graceful degradation when Redis is not available:
    - Missing redis-py library → DISABLED status
    - Disabled in config → DISABLED status
    - Connection failure → UNAVAILABLE status
    - Demo mode → Synthetic data for frontend testing

    Usage:
        from config_manager import get_config
        from backend.redis_client import RedisClient

        config = get_config()
        redis_client = RedisClient(config)

        status = redis_client.get_status()
        metrics = redis_client.get_metrics()
    """

    # Status constants
    STATUS_UP = "UP"
    STATUS_DOWN = "DOWN"
    STATUS_DISABLED = "DISABLED"
    STATUS_UNAVAILABLE = "UNAVAILABLE"

    # Mode constants
    MODE_DEMO = "DEMO"
    MODE_LIVE = "LIVE"
    MODE_DISABLED = "DISABLED"

    def __init__(self, config_manager: Optional[Any] = None):
        """
        Initialize Redis client wrapper.

        Args:
            config_manager: ConfigManager instance for reading cache configuration.
                           If None, creates a new ConfigManager instance.
        """
        self.logger = logging.getLogger(__name__)

        # ConfigManager is still used for backend.cache.* infrastructure config
        if config_manager is None:
            from config_manager import get_config

            config_manager = get_config()

        self._config_manager = config_manager
        self._client: Optional[Any] = None
        self._connection_pool: Optional[Any] = None
        self._last_ping_ms: Optional[float] = None  # how long Redis took to answer
        self._last_ping_success: Optional[bool] = None  # None until the first ping
        self._connection_attempts: int = 0
        self._last_error: Optional[str] = None  # the exception's type: API callers read it
        self._config: Dict[str, Any] = {"enabled": False}

        # Demo mode detection
        self._demo_mode = self._is_demo_mode()

        # Initialize connection if enabled and not in demo mode
        if not self._demo_mode:
            self._initialize_connection()

    def _is_demo_mode(self) -> bool:
        """Check if demo mode is active via Settings."""
        from settings import get_settings

        return get_settings().demo_mode

    def _get_redis_config(self) -> Dict[str, Any]:
        """
        Extract Redis configuration from ConfigManager and the environment.

        Returns:
            ``enabled``, the server's ``host``, ``port`` and ``db``, and ``options``, the
            connection pool's arguments. ``options`` can hold the password.

        Raises:
            ValueError: The URL is not a usable redis:// or rediss:// URL. The message never
                quotes the URL, which can hold the password.
        """
        cache_config = self._config_manager.get("backend.cache", {})

        # Check if cache is enabled and type is redis
        if not cache_config.get("enabled", False) or cache_config.get("type", "memory") != "redis":
            return {"enabled": False}

        default_url = f"redis://{BackendConstants.REDIS_DEFAULT_HOST}:{BackendConstants.REDIS_DEFAULT_PORT}/{BackendConstants.REDIS_DEFAULT_DB}"
        redis_url = os.getenv(BackendConstants.REDIS_URL_ENV_VAR, cache_config.get("redis_url", default_url))
        if not redis_url.lower().startswith(("redis://", "rediss://")):
            raise ValueError("REDIS_URL must start with redis:// or rediss://")
        try:
            parsed = parse_url(redis_url)
        except ValueError:
            # The parser's own message can quote a piece of the password.
            raise ValueError("REDIS_URL cannot be parsed; percent-encode any special character in its password") from None

        options = {
            "host": BackendConstants.REDIS_DEFAULT_HOST,
            "port": BackendConstants.REDIS_DEFAULT_PORT,
            "db": BackendConstants.REDIS_DEFAULT_DB,
            "socket_timeout": BackendConstants.REDIS_SOCKET_TIMEOUT,
            "socket_connect_timeout": BackendConstants.REDIS_CONNECT_TIMEOUT,
            **parsed,
        }

        if not options.get("password"):
            secret = resolve_secret_detail(BackendConstants.REDIS_PASSWORD_ENV_VAR)
            if secret.missing_file_var:
                self.logger.warning(f"{secret.missing_file_var} is set but names no existing file, so it is ignored")
            if secret.value:
                options["password"] = secret.value

        ca_file = os.getenv(BackendConstants.REDIS_CA_FILE_ENV_VAR)
        if options.get("connection_class") is SSLConnection:
            if options.get("ssl_cert_reqs", "required") != "required" or options.get("ssl_check_hostname", True) is not True:
                raise ValueError("REDIS_URL must not turn certificate checks off")
            if ca_file:
                options["ssl_ca_certs"] = ca_file
        elif ca_file:
            self.logger.warning(f"{BackendConstants.REDIS_CA_FILE_ENV_VAR} is ignored: the connection is not encrypted, because REDIS_URL starts with redis://, not rediss://")

        return {"enabled": True, "host": options["host"], "port": options["port"], "db": options["db"], "options": options}

    def _initialize_connection(self) -> bool:
        """
        Initialize Redis connection if library is available and enabled.

        Returns:
            True if Redis answered, False otherwise. A server that does not answer yet is
            tried again by the next status request.
        """
        if not REDIS_AVAILABLE:
            return bool(
                self._no_pool_for_you(
                    "Redis library not installed - Redis integration disabled",
                    "redis-py library not installed",
                )
            )
        try:
            self._config = self._get_redis_config()
        except (ValueError, OSError) as e:
            # OSError: a password file canopy may not read.
            self._config = {"enabled": True, "host": None, "port": None}
            self._last_error = str(e) if isinstance(e, ValueError) else type(e).__name__
            self.logger.error(f"Redis is not configured: {e}")
            return False

        if not self._config["enabled"]:
            return bool(
                self._no_pool_for_you(
                    "Redis disabled in configuration",
                    "Redis disabled in configuration",
                )
            )
        try:
            return self._create_connection_pool(self._config)
        except Exception as e:
            self._ping_gets_no_pong(e)
            return False

    def _create_connection_pool(self, config: Dict[str, Any]) -> bool:
        self._connection_pool = redis.ConnectionPool(**config["options"], decode_responses=True)
        self._client = redis.Redis(connection_pool=self._connection_pool)
        self._connection_attempts += 1
        return self._ping()

    def _no_pool_for_you(self, arg0, arg1):
        self.logger.info(arg0)
        self._last_error = arg1
        return False

    def _ping(self) -> bool:
        """
        Test Redis connection with ping command.

        Returns:
            True if ping successful, False otherwise.
        """
        if self._client is None:
            return False

        started = time.perf_counter()
        try:
            self._client.ping()
        except Exception as e:
            return self._ping_gets_no_pong(e)

        if not self._last_ping_success:
            self.logger.info(f"Redis connection established: {self._where()}")
        self._last_ping_ms = round((time.perf_counter() - started) * 1000, 2)
        self._last_ping_success = True
        self._last_error = None
        return True

    def _ping_gets_no_pong(self, e: Exception) -> bool:
        error = outbound_error_text(e)
        # The Redis tab pings every few seconds, so log a failure when it starts or changes.
        if self._last_ping_success is not False or error != self._last_error:
            self.logger.warning(f"Redis connection failed: {self._where()}: {type(e).__name__}: {e}")
        self._last_error = error
        self._last_ping_success = False
        return False

    def _where(self) -> str:
        """The server, without its credentials."""
        return f"{self._config.get('host')}:{self._config.get('port')}/{self._config.get('db')}"

    def get_status(self) -> Dict[str, Any]:
        """
        Get Redis connection status for REST endpoint.

        Returns:
            Standardized status dictionary with:
            - status: "UP" | "DOWN" | "DISABLED" | "UNAVAILABLE"
            - mode: "DEMO" | "LIVE" | "DISABLED"
            - message: Human-readable status description
            - details: Service-specific information
        """
        timestamp = datetime.now(UTC).isoformat().replace("+00:00", "Z")

        # Demo mode - return synthetic healthy status
        if self._demo_mode:
            return {
                "status": self.STATUS_UP,
                "mode": self.MODE_DEMO,
                "message": "Redis integration running in demo mode (simulated)",
                "timestamp": timestamp,
                "details": {
                    "demo_mode": True,
                    "simulated": True,
                    "version": "7.2.0 (simulated)",
                    "connected_clients": 1,
                    "uptime_seconds": 86400,
                },
            }

        # Redis library not available
        if not REDIS_AVAILABLE:
            return {
                "status": self.STATUS_DISABLED,
                "mode": self.MODE_DISABLED,
                "message": "Redis integration disabled: redis-py library not installed",
                "timestamp": timestamp,
                "details": {
                    "redis_available": False,
                    "install_hint": "pip install redis",
                },
            }

        # Check if disabled in config
        config = self._config
        if not config.get("enabled", False):
            return {
                "status": self.STATUS_DISABLED,
                "mode": self.MODE_DISABLED,
                "message": "Redis integration disabled in configuration",
                "timestamp": timestamp,
                "details": {
                    "config_enabled": False,
                    "config_path": "backend.cache.enabled",
                },
            }

        # No client initialized - unavailable
        if self._client is None:
            return {
                "status": self.STATUS_UNAVAILABLE,
                "mode": self.MODE_LIVE,
                "message": f"Redis unavailable: {self._last_error or 'connection not established'}",
                "timestamp": timestamp,
                "details": {
                    "host": config.get("host", BackendConstants.REDIS_DEFAULT_HOST),
                    "port": config.get("port", BackendConstants.REDIS_DEFAULT_PORT),
                    "connection_attempts": self._connection_attempts,
                    "last_error": self._last_error,
                },
            }

        if not self._ping():
            return {
                "status": self.STATUS_DOWN,
                "mode": self.MODE_LIVE,
                "message": f"Redis connection failed: {self._last_error or 'ping failed'}",
                "timestamp": timestamp,
                "details": {
                    "host": config.get("host", BackendConstants.REDIS_DEFAULT_HOST),
                    "port": config.get("port", BackendConstants.REDIS_DEFAULT_PORT),
                    "last_error": self._last_error,
                    "connection_attempts": self._connection_attempts,
                },
            }
        # Get server info for details
        try:
            info = self._client.info(section="server")
            memory_info = self._client.info(section="memory")
            clients_info = self._client.info(section="clients")

            return {
                "status": self.STATUS_UP,
                "mode": self.MODE_LIVE,
                "message": "Redis connection healthy",
                "timestamp": timestamp,
                "details": {
                    "host": config.get("host", BackendConstants.REDIS_DEFAULT_HOST),
                    "port": config.get("port", BackendConstants.REDIS_DEFAULT_PORT),
                    "version": info.get("redis_version", "unknown"),
                    "uptime_seconds": info.get("uptime_in_seconds", 0),
                    "connected_clients": clients_info.get("connected_clients", 0),
                    "used_memory_human": memory_info.get("used_memory_human", "unknown"),
                    "latency_ms": self._last_ping_ms,
                },
            }
        except Exception as e:
            self.logger.warning(f"Failed to get Redis info: {e}")
            return {
                "status": self.STATUS_UP,
                "mode": self.MODE_LIVE,
                "message": "Redis connection healthy (limited info)",
                "timestamp": timestamp,
                "details": {
                    "host": config.get("host", BackendConstants.REDIS_DEFAULT_HOST),
                    "port": config.get("port", BackendConstants.REDIS_DEFAULT_PORT),
                    "info_error": outbound_error_text(e),
                },
            }

    def get_metrics(self) -> Dict[str, Any]:
        """
        Get Redis usage metrics for REST endpoint.

        Returns:
            Standardized metrics dictionary with:
            - status: Current status
            - mode: Operating mode
            - metrics: Usage statistics
        """
        timestamp = datetime.now(UTC).isoformat().replace("+00:00", "Z")

        # Demo mode - return synthetic metrics
        if self._demo_mode:
            return {
                "status": self.STATUS_UP,
                "mode": self.MODE_DEMO,
                "message": "Redis metrics (simulated demo data)",
                "timestamp": timestamp,
                "metrics": {
                    "memory": {
                        "used_memory_bytes": 1048576,
                        "used_memory_human": "1.00M",
                        "used_memory_peak_human": "1.50M",
                        "mem_fragmentation_ratio": 1.05,
                    },
                    "stats": {
                        "total_connections_received": 42,
                        "total_commands_processed": 1234,
                        "instantaneous_ops_per_sec": 10,
                        "keyspace_hits": 800,
                        "keyspace_misses": 200,
                        "hit_rate_percent": 80.0,
                    },
                    "clients": {
                        "connected_clients": 1,
                        "blocked_clients": 0,
                    },
                    "keyspace": {
                        "db0": {"keys": 25, "expires": 10, "avg_ttl": 1800000},
                    },
                },
            }

        # Redis not available or disabled
        if not REDIS_AVAILABLE or self._client is None:
            status_response = self.get_status()
            return {
                "status": status_response["status"],
                "mode": status_response["mode"],
                "message": status_response["message"],
                "timestamp": timestamp,
                "metrics": None,
            }

        # Get live metrics
        try:
            return dict(self._get_live_metrics_for_moment(timestamp))
        except Exception as e:
            self.logger.error(f"Failed to get Redis metrics: {type(e).__name__}: {e}")
            return {
                "status": self.STATUS_DOWN,
                "mode": self.MODE_LIVE,
                "message": f"Failed to retrieve Redis metrics: {outbound_error_text(e)}",
                "timestamp": timestamp,
                "metrics": None,
            }

    def _get_live_metrics_for_moment(self, timestamp):
        memory_info = self._client.info(section="memory")
        stats_info = self._client.info(section="stats")
        clients_info = self._client.info(section="clients")
        keyspace_info = self._client.info(section="keyspace")

        # Calculate hit rate
        hits = stats_info.get("keyspace_hits", 0)
        misses = stats_info.get("keyspace_misses", 0)
        total = hits + misses
        hit_rate = round((hits / total) * 100, 2) if total > 0 else 0.0

        return {
            "status": self.STATUS_UP,
            "mode": self.MODE_LIVE,
            "message": "Redis metrics retrieved successfully",
            "timestamp": timestamp,
            "metrics": {
                "memory": {
                    "used_memory_bytes": memory_info.get("used_memory", 0),
                    "used_memory_human": memory_info.get("used_memory_human", "0B"),
                    "used_memory_peak_human": memory_info.get("used_memory_peak_human", "0B"),
                    "mem_fragmentation_ratio": memory_info.get("mem_fragmentation_ratio", 0),
                },
                "stats": {
                    "total_connections_received": stats_info.get("total_connections_received", 0),
                    "total_commands_processed": stats_info.get("total_commands_processed", 0),
                    "instantaneous_ops_per_sec": stats_info.get("instantaneous_ops_per_sec", 0),
                    "keyspace_hits": hits,
                    "keyspace_misses": misses,
                    "hit_rate_percent": hit_rate,
                },
                "clients": {
                    "connected_clients": clients_info.get("connected_clients", 0),
                    "blocked_clients": clients_info.get("blocked_clients", 0),
                },
                "keyspace": keyspace_info,
            },
        }

    def is_available(self) -> bool:
        """
        Check if Redis is available for use.

        Returns:
            True if Redis is available (including demo mode), False otherwise.
        """
        if self._demo_mode:
            return True

        return False if not REDIS_AVAILABLE or self._client is None else self._ping()

    def async_client(self) -> Optional[Any]:
        """A separate client for the event loop, or ``None`` when Redis is off or its configuration was refused."""
        options = dict(self._config.get("options", {}))
        if not options:
            return None
        if options.pop("connection_class", None) is SSLConnection:
            options["connection_class"] = redis.asyncio.SSLConnection
        # One retry, at once: the server may have closed a connection that was idle.
        pool = redis.asyncio.ConnectionPool(**options, decode_responses=True, retry=Retry(NoBackoff(), 1))
        return redis.asyncio.Redis.from_pool(pool)

    def close(self) -> None:
        """Close Redis connection and cleanup resources."""
        if self._connection_pool is not None:
            try:
                self._connection_pool.disconnect()
                self.logger.info("Redis connection pool closed")
            except Exception as e:
                self.logger.warning(f"Error closing Redis connection pool: {e}")

        self._client = None
        self._connection_pool = None


# Global instance for singleton pattern
_redis_client_instance: Optional[RedisClient] = None
_redis_lock = threading.Lock()


def get_redis_client(config_manager: Optional[Any] = None, force_new: bool = False) -> RedisClient:
    """
    Get global RedisClient instance (singleton pattern).

    Args:
        config_manager: Optional ConfigManager instance
        force_new: If True, create new instance even if one exists

    Returns:
        RedisClient instance
    """
    global _redis_client_instance

    if _redis_client_instance is None or force_new:
        with _redis_lock:
            if _redis_client_instance is None or force_new:
                if force_new and _redis_client_instance is not None:
                    _redis_client_instance.close()
                _redis_client_instance = RedisClient(config_manager)

    return _redis_client_instance
