"""Tokens kept in memory and in Redis, while Redis comes and goes."""

import asyncio

import pytest

import shared_tokens
from csrf import CsrfTokenStore

pytestmark = pytest.mark.unit


class FakeRedis:
    """The four commands canopy uses. ``util/redis_integration_test.bash`` runs them on a real server."""

    def __init__(self):
        self.data = {}
        self.down = self.hangs = False
        self.calls = 0

    async def _answer(self, result):
        self.calls += 1
        if self.hangs:
            await asyncio.sleep(60)
        if self.down:
            raise ConnectionError("refused")
        return result()

    async def getex(self, key, ex):
        return await self._answer(lambda: self.data.get(key))

    async def set(self, key, value, ex):
        await self._answer(lambda: self.data.update({key: value}))

    async def delete(self, *keys):
        await self._answer(lambda: [self.data.pop(key, None) for key in keys])

    async def aclose(self):
        pass


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def server(monkeypatch, clock):
    fake = FakeRedis()
    monkeypatch.setattr(shared_tokens, "_redis", shared_tokens.RedisTokens(fake, ttl_seconds=3600, clock=clock))
    return fake


def _run(function, *args):
    return asyncio.run(function("csrf", *args))


def test_a_token_minted_during_an_outage_reaches_redis_later(server, clock):
    store = CsrfTokenStore()
    server.down = True
    token = _run(shared_tokens.mint, store)
    assert _run(shared_tokens.validate, store, token)
    server.down = False
    clock.now += 6
    assert _run(shared_tokens.validate, store, token)
    assert _run(shared_tokens.validate, CsrfTokenStore(), token)


def test_a_failure_keeps_requests_off_redis_for_five_seconds(server, clock):
    store = CsrfTokenStore()
    token = _run(shared_tokens.mint, store)
    server.down = True
    assert _run(shared_tokens.validate, store, token)
    server.calls = 0
    clock.now += 4.9
    assert _run(shared_tokens.validate, store, token)
    assert server.calls == 0
    clock.now += 0.2
    assert _run(shared_tokens.validate, store, token)
    assert server.calls == 1


def test_a_server_that_never_answers_costs_half_a_second(server):
    store = CsrfTokenStore()
    token = _run(shared_tokens.mint, store)
    server.hangs = True

    async def timed():
        started = asyncio.get_running_loop().time()
        assert await shared_tokens.validate("csrf", store, token)
        return asyncio.get_running_loop().time() - started

    assert asyncio.run(timed()) < 2


def test_a_revocation_made_during_an_outage_is_repeated(server, clock):
    store = CsrfTokenStore()
    revoked, other = _run(shared_tokens.mint, store), _run(shared_tokens.mint, store)
    server.down = True
    _run(shared_tokens.revoke, store, revoked)
    server.down = False
    assert len(server.data) == 2
    clock.now += 6
    assert not _run(shared_tokens.validate, store, revoked)
    assert _run(shared_tokens.validate, store, other)
    assert len(server.data) == 1


def test_a_revocation_wins_over_a_validation_already_waiting_for_redis(server):
    store = CsrfTokenStore()
    token = _run(shared_tokens.mint, store)

    async def race():
        answered = asyncio.Event()
        original = server.getex

        async def slow(key, ex):
            value = await original(key, ex)
            await answered.wait()
            return value

        server.getex = slow
        validation = asyncio.create_task(shared_tokens.validate("csrf", store, token))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        await shared_tokens.revoke("csrf", store, token)
        answered.set()
        return await validation

    assert asyncio.run(race()) is False
    assert not _run(shared_tokens.validate, store, token)
    assert not server.data


def test_another_value_in_redis_does_not_count(server):
    token = _run(shared_tokens.mint, CsrfTokenStore(), "one")
    assert not _run(shared_tokens.validate, CsrfTokenStore(), token, "two")
    assert _run(shared_tokens.validate, CsrfTokenStore(), token, "one")


@pytest.mark.parametrize("presented", ["", None, 123, "\xa0", "\ud800"])
def test_a_malformed_token_is_a_mismatch(server, presented):
    assert not _run(shared_tokens.validate, CsrfTokenStore(), presented)
