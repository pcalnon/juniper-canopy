# Redis Integration Manual

How to connect canopy to a Redis server that has a password or TLS, and what to do when the tab does not read **UP**.

**Last Updated:** December 31, 2026

Canopy keeps two things in Redis, dashboard sign-ins and CSRF tokens (`src/shared_tokens.py`), and reads the server's
health and statistics for the **Redis** tab (`src/backend/redis_client.py`). Metrics, topology and rate limits are not in
Redis.

## Keep sign-ins across a restart

Without Redis, a canopy restart signs everyone out, and the training buttons of a dashboard left open are refused until
it is reloaded. With Redis both keep working. Sign-ins also need a fixed key to sign the session cookie; without one
canopy makes a new key at each start, and says so in the log when it has an API key and Redis.

```bash
(umask 077; openssl rand -hex 32 > /run/secrets/canopy_session_key)
export JUNIPER_CANOPY_SESSION_SECRET_KEY_FILE=/run/secrets/canopy_session_key
```

- **A rotated API key still ends every sign-in**, at the restart that picks it up.
- **Redis never holds a token**, only its SHA-256, and for a sign-in a scrypt hash of the API key. Entries expire after
  `JUNIPER_CANOPY_CSRF_TOKEN_TTL_SECONDS` (default 3600) without use.
- **Canopy keeps every token in memory too**, so an outage changes nothing until canopy restarts. After a failure it
  leaves Redis alone for 5 seconds.
- **A sign-out during an outage is sent when Redis returns.** If canopy also restarts before that, the sign-out is lost,
  and a copy of that session's cookie works again until its entry expires.

## Connect to a server with a password

Put the password in a file and leave it out of the URL. A URL is easy to leak through logs and process listings.

```bash
export REDIS_URL=redis://redis.example.com:6379/0
export REDIS_PASSWORD_FILE=/run/secrets/redis_password
```

Canopy uses the file only when the URL has no password. An empty file means no password. If you do put a password in the
URL, percent-encode its special characters (`@` becomes `%40`).

## Connect with TLS

Start the URL with `rediss://`. When a private CA signed the server's certificate, name the CA's certificate too.

```bash
export REDIS_URL=rediss://redis.example.com:6379/0
export REDIS_PASSWORD_FILE=/run/secrets/redis_password
export REDIS_CA_FILE=/etc/juniper/redis-ca.crt
```

Canopy checks the certificate and the host name on every connection. It refuses a URL that turns either check off
(`ssl_cert_reqs`, `ssl_check_hostname`).

Python 3.13 and later refuse a CA certificate without a key usage extension. With `openssl req -x509`, add
`-addext keyUsage=critical,keyCertSign,cRLSign`.

## Turn Redis off

```bash
export CASCOR_BACKEND_CACHE_ENABLED=false
```

The tab then reads **DISABLED** and canopy opens no connection. `backend.cache.enabled: false` in `conf/app_config.yaml`
does the same.

## Troubleshooting

| The tab or API says | Meaning | What to do |
|---------------------|---------|------------|
| `UNAVAILABLE`, naming `REDIS_URL` | The URL was refused, so canopy never connected | Fix the URL and restart canopy |
| `UNAVAILABLE: PermissionError` | Canopy may not read the password file | Fix the file's owner or mode and restart |
| `DOWN: ConnectionError` | Nothing answered, or the TLS handshake failed | Read the log line; it has the full error |
| `DOWN: TimeoutError` | The server did not answer within 0.5 s | Check the address, firewall and NetworkPolicy |
| `DOWN: AuthenticationError` | The password is missing or wrong | Check `REDIS_PASSWORD_FILE` |

The API names only the type of an error. The log has its text, once each time a failure starts or changes:

```text
Redis connection failed: localhost:6379/0: ConnectionError: Error 111 connecting to localhost:6379. Connection refused.
```

Canopy tries a server that is **DOWN** again on every refresh, so the tab recovers without a restart. It reads the
variables and the password file once, so a change to them needs a restart.

## Test against real servers

```bash
bash util/redis_integration_test.bash
```

The script starts two throwaway servers in Docker, a plain one and one that serves TLS only and wants a password, and
runs `src/tests/integration/test_redis_real_instance.py` against each. CI runs it too.
