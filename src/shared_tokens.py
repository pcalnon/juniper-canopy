"""Tokens canopy hands out, kept in memory and, when there is one, in Redis.

Memory alone loses them when canopy restarts: every open dashboard is signed out and its
training buttons are refused until it is reloaded. Redis alone would make canopy depend on
it. So a token is good if either knows it, and canopy works the same while Redis is away.

Redis holds ``canopy:<kind>:<sha256 of the token>``, never the token itself. The design is
juniper-ml's ``notes/JUNIPER_2026-12-31_JUNIPER-CANOPY_REDIS-CONNECTION-DESIGN.md`` §5.
"""

import asyncio
import hashlib
import hmac
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any, Optional

from canopy_constants import BackendConstants
from csrf import CsrfTokenStore

logger = logging.getLogger("juniper_canopy.shared_tokens")

_PRESENT = "1"


class RedisTokens:
    """The copy in Redis. No method raises when Redis fails, or waits long for it."""

    def __init__(self, client: Any, ttl_seconds: int, clock: Callable[[], float] = time.monotonic) -> None:
        self._client = client
        self._ttl = ttl_seconds
        self._clock = clock
        self._up: Optional[bool] = None  # None until the first answer
        self._paused_until = 0.0
        # Revoked keys and when Redis will have dropped them anyway. Never honoured again, even if Redis still has one.
        self._revoked: dict[str, float] = {}
        self._unsent: set[str] = set()  # the revoked keys Redis has not yet been told of

    async def get(self, key: str) -> Optional[str]:
        """The key's value, with its expiry renewed; ``None`` if Redis has no such key or no answer."""
        value = await self._run(lambda: self._client.getex(key, ex=self._ttl))
        return None if key in self._revoked else value

    async def put(self, key: str, value: str) -> None:
        await self._run(lambda: self._client.set(key, value, ex=self._ttl))
        if key in self._revoked:  # while this was on its way, so it may have arrived after the deletion
            self._unsent.add(key)
            await self._run()

    async def revoke(self, key: str) -> None:
        """Delete the key now, or when Redis is next reachable."""
        now = self._clock()
        self._revoked = {k: until for k, until in self._revoked.items() if until > now}
        self._unsent &= self._revoked.keys()
        self._revoked[key] = now + self._ttl
        self._unsent.add(key)
        await self._run()

    async def close(self) -> None:
        self._paused_until = 0.0  # the last chance to send a deletion
        await self._run()
        await self._client.aclose()

    async def _run(self, command: Optional[Callable[[], Awaitable[Any]]] = None) -> Any:
        """Send the deletions that are due, then ``command``. ``None`` when Redis does not answer."""
        if self._clock() < self._paused_until or not (command or self._unsent):
            return None
        try:
            async with asyncio.timeout(BackendConstants.REDIS_SOCKET_TIMEOUT):
                if unsent := tuple(self._unsent):
                    await self._client.delete(*unsent)
                    self._unsent.difference_update(unsent)
                result = await command() if command else None
        except Exception as e:
            self._paused_until = self._clock() + BackendConstants.REDIS_PAUSE_SECONDS
            if self._up is not False:
                logger.warning("Redis is not answering, so sign-ins and CSRF tokens are kept in memory only: %s: %s", type(e).__name__, e)
            self._up = False
            return None
        if not self._up:
            logger.info("Sign-ins and CSRF tokens are kept in Redis")
        self._up = True
        return result


_redis: Optional[RedisTokens] = None


def use_redis(redis: Optional[RedisTokens]) -> None:
    """Keep a copy of every token in ``redis`` from now on, or in memory alone for ``None``."""
    global _redis
    _redis = redis


def _key(kind: str, token: str) -> str:
    return f"canopy:{kind}:{hashlib.sha256(token.encode('utf-8', 'surrogatepass')).hexdigest()}"


async def mint(kind: str, store: CsrfTokenStore, value: str = _PRESENT) -> str:
    """A new token. ``value`` is what Redis must still hold for its copy to count."""
    token = store.mint()
    if _redis:
        await _redis.put(_key(kind, token), value)
    return token


async def validate(kind: str, store: CsrfTokenStore, token: Any, value: str = _PRESENT) -> bool:
    """True when either store knows the token. Renews it in both."""
    if not token or not isinstance(token, str):
        return False
    if not _redis:
        return store.validate(token)
    found = await _redis.get(_key(kind, token))
    shared = found is not None and hmac.compare_digest(found.encode(), value.encode())
    if store.validate(token):
        if not shared:  # minted while Redis was away, or Redis lost it
            await _redis.put(_key(kind, token), value)
        return True
    if shared:  # minted before a restart
        store.add(token)
    return shared


async def revoke(kind: str, store: CsrfTokenStore, token: str) -> None:
    store.revoke(token)
    if _redis:
        await _redis.revoke(_key(kind, token))
