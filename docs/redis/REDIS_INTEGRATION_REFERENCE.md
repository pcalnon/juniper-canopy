# Redis Integration Reference

Variables, statuses and API fields of canopy's Redis client, `src/backend/redis_client.py`.

**Last Updated:** December 31, 2026

## Environment variables

Canopy reads these from the process environment, not from `.env`.

| Variable | Default | Meaning |
|----------|---------|---------|
| `REDIS_URL` | `backend.cache.redis_url` in `conf/app_config.yaml`, `redis://localhost:6379/0` | `redis://` or, for TLS, `rediss://`: `rediss://[user[:password]@]host[:port][/db]` |
| `REDIS_PASSWORD_FILE` | unset | A file holding the password. Used when the URL has none |
| `REDIS_PASSWORD` | unset | The password itself. Used when the URL has none and no password file exists |
| `REDIS_CA_FILE` | the system's CAs | The CA certificate that signed a `rediss://` server's certificate. Ignored, with a warning, for `redis://` |
| `CASCOR_BACKEND_CACHE_ENABLED` | `true` | `false` turns the client off |
| `JUNIPER_CANOPY_SESSION_SECRET_KEY_FILE` (or `JUNIPER_CANOPY_SESSION_SECRET_KEY`) | a new key at each start | Signs the session cookie. Sign-ins outlive a restart only when it is fixed |

In `conf/app_config.yaml` the client reads `backend.cache.enabled`, `type` (it connects only for `redis`) and
`redis_url`. It does not read `ttl_seconds` or `max_memory_mb`.

Connecting and each reply have a 0.5 s limit (`BackendConstants.REDIS_CONNECT_TIMEOUT` and `REDIS_SOCKET_TIMEOUT`).

## Keys

Demo mode writes none. Each key expires `JUNIPER_CANOPY_CSRF_TOKEN_TTL_SECONDS` after its last use.

| Key | Value |
|-----|-------|
| `canopy:session:<SHA-256 of the session id>` | A scrypt hash of the API key the user signed in with, salted with the session signing key |
| `canopy:csrf:<SHA-256 of the token>` | `1` |

## Statuses

| Status | Mode | Meaning |
|--------|------|---------|
| `UP` | `LIVE` | The server answered a ping |
| `UP` | `DEMO` | Demo mode: the values are simulated |
| `DOWN` | `LIVE` | The server did not answer; canopy asks again on the next request |
| `UNAVAILABLE` | `LIVE` | The configuration was refused, so there is no connection to try |
| `DISABLED` | `DISABLED` | The client is turned off, or redis-py is not installed |

## API

Both routes need the API key when canopy has one, and answer `200` for every status above.

### `GET /api/v1/redis/status`

```json
{
  "status": "UP",
  "mode": "LIVE",
  "message": "Redis connection healthy",
  "timestamp": "2026-12-31T11:05:30.255418Z",
  "details": {
    "host": "localhost",
    "port": 6379,
    "version": "7.4.11",
    "uptime_seconds": 23,
    "connected_clients": 1,
    "used_memory_human": "1.04M",
    "latency_ms": 0.24
  }
}
```

`latency_ms` is how long the ping took. When the status is `DOWN`, `details` has `host`, `port`, `connection_attempts`
and `last_error`, the type of the exception.

### `GET /api/v1/redis/metrics`

Adds `metrics`, which is `null` unless the status is `UP`:

| Key | Fields |
|-----|--------|
| `memory` | `used_memory_bytes`, `used_memory_human`, `used_memory_peak_human`, `mem_fragmentation_ratio` |
| `stats` | `total_connections_received`, `total_commands_processed`, `instantaneous_ops_per_sec`, `keyspace_hits`, `keyspace_misses`, `hit_rate_percent` |
| `clients` | `connected_clients`, `blocked_clients` |
| `keyspace` | One entry per database that has keys |

## Files

| File | Role |
|------|------|
| `src/backend/redis_client.py` | The client |
| `src/shared_tokens.py` | Sign-ins and CSRF tokens, in memory and in Redis |
| `src/frontend/components/redis_panel.py` | The **Redis** tab |
| `src/tests/unit/backend/test_redis_client.py`, `src/tests/unit/test_shared_tokens.py` | Unit tests |
| `src/tests/integration/test_redis_real_instance.py` | Tests against a real server |
| `util/redis_integration_test.bash` | Runs those against a plain and a TLS-only server |
