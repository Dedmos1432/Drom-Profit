"""Redis protocol integration with an in-process synthetic transport."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event
from time import monotonic, sleep
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from redis.exceptions import NoPermissionError, TimeoutError as RedisTimeout

from app.errors import APIError
from app.main import create_app
from app.redis_connection import RedisSettings
from app.services import egress
from app.services.egress import Budget, EgressCoordinator, Policy
from app.services.listing_cache import ListingCache
from core_http_helpers import SNAPSHOTS


def target(index=0):
    listing = SNAPSHOTS[index]
    return {"source": listing["source"], "listing_id": listing["listing_id"],
            "canonical_url": listing["listing_url"], "provider_mode": "live"}


@pytest.fixture
def settings(monkeypatch):
    file = os.environ.get("DROM_TEST_REDIS_URL_FILE")
    if not file:
        pytest.skip("Requires the isolated Compose Redis")
    monkeypatch.setenv("DROM_REDIS_URL_FILE", file)
    monkeypatch.setenv("DROM_REDIS_NAMESPACE", f"test-{uuid4().hex}")
    monkeypatch.setenv("DROM_LISTING_CACHE_TTL_SECONDS", "120")
    return RedisSettings.from_env()


@pytest.fixture
def gate(settings):
    if os.environ.get("DROM_TEST_REDIS_EXPECT_DOWN") == "1":
        pytest.skip("Requires a running Redis")
    with settings.connect() as client:
        value = EgressCoordinator(ListingCache(client, settings), Policy(f"test-{uuid4().hex}", uuid4().hex))
        assert not value.ready()
        seed(value)
        yield value


def seed(gate):
    authority = {"generation": gate.policy.generation, "policy": gate.policy.signature,
                 "status": "ready", "next_start": 0, "cooldown_until": 0}
    assert gate.client.set(gate.keys[0], json.dumps(authority), nx=True)


def state(gate):
    return json.loads(gate.client.get(gate.keys[0]))


def flight(gate, identity=None):
    value, delay = gate._try_flight(identity or target(), Budget(gate.policy))
    assert value is not None and delay is None
    return value


def rejected(function, *args, status=503):
    with pytest.raises(APIError) as failure:
        function(*args)
    assert failure.value.status_code == status
    return failure.value


def expire(gate, key):
    value = gate.client.get(key)
    assert value
    gate.client.set(key, value, px=1)
    deadline = monotonic() + 1
    while gate.client.pttl(key) >= 0 and monotonic() < deadline:
        sleep(0.005)


def test_single_flight_and_fenced_publication(gate, settings):
    fetch_started, follower_wait, deliver = Event(), Event(), Event()
    calls = []

    def synthetic(current):
        permit = gate.reserve(current)
        gate.start(permit)
        calls.append("sent")
        fetch_started.set()
        assert deliver.wait(timeout=5)
        gate.complete(permit)
        return SNAPSHOTS[0]

    with settings.connect() as second_client, ThreadPoolExecutor(max_workers=2) as pool:
        other = EgressCoordinator(ListingCache(second_client, settings), gate.policy)
        original = other._try_flight

        def observe(identity, budget):
            result = original(identity, budget)
            if result[0] is None:
                follower_wait.set()
            return result

        other._try_flight = observe
        first = pool.submit(gate.snapshot, target(), synthetic)
        try:
            assert fetch_started.wait(timeout=5)
            second = pool.submit(other.snapshot, target(), synthetic)
            assert follower_wait.wait(timeout=5)
        finally:
            deliver.set()
        assert first.result(timeout=5) == second.result(timeout=5) == SNAPSHOTS[0]
    assert calls == ["sent"]


def test_wrong_owner_and_takeover(gate):
    old = flight(gate)
    forged = replace(old, owner=uuid4().hex)
    rejected(gate.release, forged)
    rejected(gate.reserve, forged)
    assert gate.client.pttl(old.key) > 0
    expire(gate, old.key)
    replacement = flight(gate)
    assert old.owner != replacement.owner
    rejected(gate.reserve, old)
    rejected(gate.publish, target(), old, SNAPSHOTS[0])
    rejected(gate.release, old)
    rejected(gate.publish, target(), replacement, SNAPSHOTS[0])  # No completed hop.
    permit = gate.reserve(replacement)
    gate.start(permit)
    rejected(gate.start, permit)  # One consumption.
    rejected(gate.complete, replace(permit, flight=forged))
    gate.complete(permit)
    gate.publish(target(), replacement, SNAPSHOTS[0])
    gate.release(replacement)
    assert gate.cache.get(target()) == SNAPSHOTS[0]
    with pytest.raises(NoPermissionError):
        gate.client.delete(gate.keys[0])


def test_common_slot_interval_across_namespaces(gate, settings):
    starts = []

    def synthetic(worker, current):
        permit = worker.reserve(current)
        worker.start(permit)
        starts.append(monotonic())
        worker.complete(permit)

    with settings.connect() as client:
        other = EgressCoordinator(ListingCache(client, replace(settings, namespace="test-independent")), gate.policy)
        first = flight(gate)
        second = flight(other, target(1))
        synthetic(gate, first)
        synthetic(other, second)
        assert starts[1] - starts[0] >= 3
        assert state(gate)["next_start"] > 0


def test_expired_permit_and_unresolved_slot_fail_closed(gate):
    current = flight(gate)
    permit = gate.reserve(current)
    sleep(gate.policy.start_window_ms / 1000)
    rejected(gate.start, permit)
    gate.abort_before_send(permit)
    assert state(gate)["status"] == "ready"
    # Next-start still accounts for the complete original start window.
    permit = gate.reserve(current)
    gate.start(permit)
    expire(gate, gate.keys[1])
    expire(gate, current.key)
    assert not gate.ready()
    rejected(gate.complete, permit)
    rejected(gate.snapshot, target(1), lambda _: pytest.fail("Pending slot must block fetch"))
    assert state(gate)["status"] == "pending"


@pytest.mark.parametrize("duration,expected", [(120, 120), (None, 60), (1, 1), (-10, 60)])
def test_cooldown_durable_and_cache_hit(gate, duration, expected):
    def completed(current):
        permit = gate.reserve(current)
        gate.start(permit)
        gate.complete(permit)
        return SNAPSHOTS[0]

    assert gate.snapshot(target(), completed) == SNAPSHOTS[0]
    current = flight(gate, target(1))
    permit = gate.reserve(current)
    gate.start(permit)
    limited = gate.rate_limited(permit, duration)
    assert limited.status_code == 429 and limited.headers["Retry-After"] == str(expected)
    assert state(gate)["status"] == "ready" and gate.client.pttl(gate.keys[1]) == -2
    assert gate.snapshot(target(), lambda _: pytest.fail("Cache hit must bypass cooldown")) == SNAPSHOTS[0]
    denied = rejected(gate.snapshot, target(1), lambda _: pytest.fail("Cooldown must block fetch"), status=429)
    assert 1 <= int(denied.headers["Retry-After"]) <= expected


def test_cooldown_never_shortens_and_overflow_pauses(gate):
    current = flight(gate)
    permit = gate.reserve(current)
    gate.start(permit)
    old = state(gate)
    sec, usec = gate.client.time()
    previous = sec * 1000 + usec // 1000 + 100_000
    gate.client.set(gate.keys[0], json.dumps(old | {"cooldown_until": previous}))
    assert gate.rate_limited(permit, 15).headers["Retry-After"] == "100"
    assert state(gate)["cooldown_until"] == previous

    # Start another isolated authority to exercise unrepresentable source durations.
    other = EgressCoordinator(gate.cache, replace(gate.policy, scope=f"test-{uuid4().hex}"))
    seed(other)
    pending = other.reserve(flight(other, target(1)))
    other.start(pending)
    rejected(other.rate_limited, pending, 2**53)
    assert state(other)["status"] == "paused"
    assert not other.ready()


def test_failed_cooldown_write_keeps_pending(gate, settings):
    permit = gate.reserve(flight(gate))
    gate.start(permit)
    before = state(gate)
    parsed = urlsplit(settings.url)
    denied_url = parsed._replace(netloc=f"drom:unauthorized@{parsed.hostname}:{parsed.port}").geturl()
    with replace(settings, url=denied_url).connect() as client:
        disconnected_worker = EgressCoordinator(ListingCache(client, settings), gate.policy)
        failure = rejected(disconnected_worker.rate_limited, permit, 120)
        assert failure.code == "source_unavailable" and "Retry-After" not in (failure.headers or {})
    assert state(gate) == before
    expire(gate, gate.keys[1])
    rejected(gate.snapshot, target(1), lambda _: pytest.fail("Unknown 429 must leave a durable fence"))


def test_wait_and_command_deadlines(gate):
    short = EgressCoordinator(gate.cache, replace(gate.policy, scope=f"test-{uuid4().hex}",
                                                  wait_ms=25, operation_ms=500))
    seed(short)
    lease = flight(short)
    rejected(short.snapshot, target(), lambda _: pytest.fail("Wait budget exhausted"))
    lease.budget.deadline = monotonic() - 1
    rejected(short.reserve, lease)
    assert short.client.pttl(short.keys[1]) == -2
    short.release(lease)


def test_late_wakeup_exhausts_flight_wait_budget(gate, monkeypatch):
    short = EgressCoordinator(gate.cache, replace(gate.policy, scope=f"test-{uuid4().hex}",
                                                  wait_ms=100, operation_ms=5000))
    seed(short)
    held = flight(short)
    elapsed = 0

    def resume_late(delay):
        nonlocal elapsed
        assert delay == 0.05
        short.release(held)
        elapsed += 1

    monkeypatch.setattr(egress, "monotonic", lambda: monotonic() + elapsed)
    monkeypatch.setattr(egress, "sleep", resume_late)
    rejected(short.snapshot, target(), lambda _: pytest.fail("No fetch after the wait budget expires"))
    assert elapsed == 1
    assert short.client.pttl(held.key) == short.client.pttl(short.keys[1]) == -2
    assert state(short)["status"] == "ready"


def test_known_unsent_can_close_slot_after_deadline(gate):
    lease = flight(gate)
    permit = gate.reserve(lease)
    expired = json.loads(gate.client.get(lease.key)) | {"deadline": 0}
    gate.client.set(lease.key, json.dumps(expired), keepttl=True)
    rejected(gate.start, permit)
    gate.abort_before_send(permit)
    assert state(gate)["status"] == "ready"


def test_restart_client_and_authority_mismatch(gate, settings, db_url):
    permit = gate.reserve(flight(gate))
    gate.start(permit)
    gate.rate_limited(permit, 300)
    before = state(gate)
    gate.client.close()
    for _ in range(2):
        with TestClient(create_app(db_url)) as backend:
            assert backend.post("/api/session").status_code == 201
    with settings.connect() as client:
        restarted = EgressCoordinator(ListingCache(client, settings), gate.policy)
        reject = rejected(restarted.snapshot, target(1), lambda _: pytest.fail("Cooldown lost"), status=429)
        assert int(reject.headers["Retry-After"]) > 0
        assert state(restarted) == before
        for changes in ({"generation": uuid4().hex}, {"interval_ms": 4000}, {"scope": f"test-{uuid4().hex}"}):
            different = EgressCoordinator(restarted.cache, replace(gate.policy, **changes))
            assert not different.ready()
            rejected(different.snapshot, target(1), lambda _: pytest.fail("Unknown authority"))
        assert state(restarted) == before


def test_redis_stopped_no_synthetic_send(settings):
    if os.environ.get("DROM_TEST_REDIS_EXPECT_DOWN") != "1":
        pytest.skip("Run with redis-test stopped")
    with settings.connect() as client:
        if os.environ.get("DROM_TEST_REDIS_EXPECT_TIMEOUT") == "1":
            with pytest.raises(RedisTimeout):
                client.ping()
        gate = EgressCoordinator(ListingCache(client, settings), Policy("test-stopped", "test-generation"))
        assert not gate.ready()
        error = rejected(gate.snapshot, target(), lambda _: pytest.fail("Redis outage must block fetch"))
        assert error.code == "source_unavailable"


@pytest.mark.parametrize("phase", ["seed", "verify"])
def test_aof_restart(phase, settings):
    run = os.environ.get("DROM_TEST_EGRESS_RESTART_ID")
    if not run or os.environ.get("DROM_TEST_EGRESS_RESTART_PHASE") != phase:
        pytest.skip("Run the isolated Redis restart sequence")
    with settings.connect() as client:
        cache = ListingCache(client, settings)
        cooling = EgressCoordinator(cache, Policy(f"test-{run}-cooling", "generation"))
        pending = EgressCoordinator(cache, Policy(f"test-{run}-pending", "generation"))
        if phase == "seed":
            seed(cooling)
            first = cooling.reserve(flight(cooling))
            cooling.start(first)
            cooling.rate_limited(first, 600)
            cooling.release(first.flight)
            seed(pending)
            second = pending.reserve(flight(pending, target(1)))
            pending.start(second)
            expire(pending, pending.keys[1])
        else:
            assert cooling.ready() and state(cooling)["next_start"] > 0
            error = rejected(cooling.snapshot, target(), lambda _: pytest.fail("Cooldown lost after restart"), status=429)
            assert 0 < int(error.headers["Retry-After"]) <= 600
            assert not pending.ready() and state(pending)["pending"]["started"]
            rejected(pending.snapshot, target(), lambda _: pytest.fail("Unknown outcome after restart"))
