"""Check the real HTTP route, PostgreSQL and Redis on synthetic worker responses."""

import json
from time import monotonic, sleep
from uuid import uuid4

import pytest

from app.errors import APIError
from app.redis_connection import RedisSettings
from app.services.egress import EgressCoordinator, Policy
from app.services.listing_cache import ListingCache
from app.services.listings.live_adapter import LiveImportAdapter

from test_listings_http_worker import worker
from test_live_parser_v1 import HOSTS, HYBRID, PHOTOS, fixture


@pytest.fixture
def live_gate(monkeypatch):
    from os import environ

    url_file = environ.get("DROM_TEST_REDIS_URL_FILE")
    if not url_file:
        pytest.skip("Requires isolated Compose Redis")
    monkeypatch.setenv("DROM_REDIS_URL_FILE", url_file)
    monkeypatch.setenv("DROM_REDIS_NAMESPACE", f"test-{uuid4().hex}")
    settings = RedisSettings.from_env()
    with settings.connect() as redis:
        gate = EgressCoordinator(ListingCache(redis, settings), Policy(f"test-{uuid4().hex}", uuid4().hex))
        assert not gate.ready()
        yield gate


def seed(gate):
    authority = {"generation": gate.policy.generation, "policy": gate.policy.signature,
                 "status": "ready", "next_start": 0, "cooldown_until": 0}
    assert gate.client.set(gate.keys[0], json.dumps(authority), nx=True)


def state(gate):
    return json.loads(gate.client.get(gate.keys[0]))


def test_live_route_imports_through_core_then_uses_cache_for_other_owner(monkeypatch, client, new_session, live_gate):
    seed(live_gate)
    redirect = HYBRID.replace("/example-city/", "/")
    body = fixture("hybrid").replace(HYBRID, redirect).encode()
    worker(monkeypatch, [(302, {"location": redirect}), (200, {"content-type": "text/html"})], body)
    starts = []
    actual_start = live_gate.start

    def observe(permit):
        actual_start(permit)
        starts.append(monotonic())

    monkeypatch.setattr(live_gate, "start", observe)
    adapter = LiveImportAdapter(live_gate, HOSTS, description_allowed=True, photo_hosts=PHOTOS)
    client.app.state.parser = adapter

    def post(owner, key):
        return client.post("/api/cars/import", json={"url": HYBRID},
                           headers=owner | {"Idempotency-Key": key})

    owner = new_session()
    key = str(uuid4())
    created = post(owner, key)
    assert created.status_code == 201, created.json()
    listing = created.json()["listing"]
    assert listing["listing_url"] == HYBRID
    assert listing["image_url"] == "https://photo.example.org/first.jpg"
    assert listing["characteristics"]["engine_volume_l"] == 1.835
    assert len(starts) == 2 and starts[1] - starts[0] >= 3
    assert state(live_gate)["status"] == "ready"
    assert post(owner, key).json() == created.json()
    duplicate = post(owner, str(uuid4()))
    assert duplicate.status_code == 409 and duplicate.json()["code"] == "duplicate_listing"

    worker(monkeypatch, [(-1, {})])
    another = post(new_session(), str(uuid4()))
    assert another.status_code == 201
    assert another.json()["listing"] == listing
    assert len(starts) == 2

    client.app.state.parser = LiveImportAdapter(live_gate, HOSTS)
    restricted = post(new_session(), str(uuid4()))
    assert restricted.status_code == 201
    restricted_listing = restricted.json()["listing"]
    assert restricted_listing["description"] is None
    assert restricted_listing["description_status"] == "unavailable"
    assert restricted_listing["image_url"] is None and restricted_listing["image_urls"] == []
    assert len(starts) == 2


def test_missing_authority_prevents_http(monkeypatch, live_gate):
    def forbidden(*args, **kwargs):
        pytest.fail("No source traffic without a Redis authority")

    monkeypatch.setattr("app.services.listings.live_adapter.guarded_get_html", forbidden)
    adapter = LiveImportAdapter(live_gate, HOSTS)
    with pytest.raises(APIError) as error:
        adapter.snapshot(adapter.canonicalize(HYBRID))
    assert error.value.status_code == 503


@pytest.mark.parametrize(("header", "state_status", "status"), [
    ("120", "ready", 429),
    ("9" * 24, "paused", 503),
])
def test_real_redis_applies_retry_after_before_returning(monkeypatch, live_gate, header, state_status, status):
    seed(live_gate)
    worker(monkeypatch, [(429, {"retry-after": header})])
    adapter = LiveImportAdapter(live_gate, HOSTS)
    target = adapter.canonicalize(HYBRID)
    with pytest.raises(APIError) as error:
        adapter.snapshot(target)
    assert error.value.status_code == status
    current = state(live_gate)
    assert current["status"] == state_status
    if status == 429:
        assert current["cooldown_until"] > 0
        assert live_gate.client.get(live_gate.keys[1]) is None
        assert error.value.headers["Retry-After"] == "120"
    else:
        assert current["pending"]["started"] is True
    assert live_gate.cache.get(target) is None


def test_explicit_config_required(monkeypatch, live_gate):
    monkeypatch.setenv("DROM_LISTINGS_SOURCE", "drom")
    monkeypatch.setenv("DROM_LISTINGS_HOSTS", "auto.drom.ru")
    monkeypatch.setenv("DROM_LISTING_EGRESS_SCOPE", live_gate.policy.scope)
    monkeypatch.setenv("DROM_LISTING_EGRESS_GENERATION", live_gate.policy.generation)
    monkeypatch.delenv("DROM_LISTINGS_ACCESS_APPROVED", raising=False)
    with pytest.raises(ValueError):
        LiveImportAdapter.from_env(live_gate.cache)
    monkeypatch.setenv("DROM_LISTINGS_ACCESS_APPROVED", "yes")
    adapter = LiveImportAdapter.from_env(live_gate.cache)
    assert adapter.canonicalize(HYBRID)["provider_mode"] == "live"
    assert adapter.photo_hosts is None and adapter.description_allowed is False


def test_lease_loss_stops_redirect(monkeypatch, live_gate):
    seed(live_gate)
    redirect = HYBRID.replace("/example-city/", "/")
    worker(monkeypatch, [(302, {"location": redirect}), (200, {"content-type": "text/html"})])
    actual_complete = live_gate.complete
    finished = []

    def lose_lease(permit):
        actual_complete(permit)
        finished.append(permit.id)
        key = permit.flight.key
        assert live_gate.client.set(key, live_gate.client.get(key), px=1)
        deadline = monotonic() + 1
        while live_gate.client.pttl(key) > 0 and monotonic() < deadline:
            sleep(0.005)

    monkeypatch.setattr(live_gate, "complete", lose_lease)
    adapter = LiveImportAdapter(live_gate, HOSTS)
    target = adapter.canonicalize(HYBRID)
    with pytest.raises(APIError) as error:
        adapter.snapshot(target)
    assert error.value.status_code == 503
    assert len(finished) == 1
    assert live_gate.cache.get(target) is None


def test_worker_death_leaves_durable_pending(monkeypatch, live_gate):
    seed(live_gate)
    worker(monkeypatch, [(-1, {})])
    adapter = LiveImportAdapter(live_gate, HOSTS)
    target = adapter.canonicalize(HYBRID)
    with pytest.raises(APIError) as error:
        adapter.snapshot(target)
    assert error.value.status_code == 503
    current = state(live_gate)
    assert current["status"] == "pending" and current["pending"]["started"]
    assert live_gate.cache.get(target) is None
