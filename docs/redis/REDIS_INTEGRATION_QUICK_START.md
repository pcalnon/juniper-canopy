# Redis Integration Quick Start

Connect canopy to a Redis server and read its state in the **Redis** tab.

**Last Updated:** December 31, 2026

Redis is optional. Canopy keeps dashboard sign-ins and CSRF tokens in it, so both outlive a canopy restart, and reads the
server's health for the tab. Without a server the tab reads **DOWN** and the rest of the dashboard works.

## 1. Start a server

```bash
docker run --rm -d --name canopy-redis -p 127.0.0.1:6379:6379 redis:7.4-alpine
```

## 2. Start canopy in service mode

Demo mode shows simulated Redis values and connects to nothing, so use service mode. `redis://localhost:6379/0` is the
default address; set `REDIS_URL` for any other. Set it in the process environment: canopy does not read it from `.env`.

```bash
conda activate JuniperCanopy1
export REDIS_URL=redis://localhost:6379/0
./try
```

## 3. Check the connection

Open the **Redis** tab. Its badges read **UP** and **LIVE**. The log has one line:

```text
Redis connection established: localhost:6379/0
```

The API gives the same answer. Add `-H "X-API-Key: ..."` when canopy has an API key.

```bash
curl -s http://localhost:8050/api/v1/redis/status
```

## Next

- [REDIS_INTEGRATION_MANUAL.md](REDIS_INTEGRATION_MANUAL.md): what canopy stores, passwords, TLS, turning Redis off, troubleshooting
- [REDIS_INTEGRATION_REFERENCE.md](REDIS_INTEGRATION_REFERENCE.md): variables, statuses, API fields
