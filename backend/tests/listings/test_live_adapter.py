"""Check the real HTTP route, PostgreSQL and Redis on synthetic worker responses."""

import json
from time import monotonic, sleep
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.errors import APIError
from app.main import create_app
from app.redis_connection import RedisSettings
from app.services.egress import EgressCoordinator, Policy
from app.services.listing_cache import ListingCache
from app.services.listings.live_adapter import LiveImportAdapter

from test_listings_http_worker import worker
from test_live_parser_v1 import HOSTS, HYBRID, fixture, rated_hybrid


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


@pytest.fixture
def live_env(monkeypatch, live_gate):
    monkeypatch.setenv("DROM_LISTINGS_SOURCE", "drom")
    monkeypatch.setenv("DROM_LISTINGS_ACCESS_APPROVED", "yes")
    monkeypatch.setenv("DROM_LISTINGS_HOSTS", "auto.drom.ru")
    monkeypatch.setenv("DROM_LISTING_EGRESS_SCOPE", live_gate.policy.scope)
    monkeypatch.setenv("DROM_LISTING_EGRESS_GENERATION", live_gate.policy.generation)
    monkeypatch.setenv("DROM_LISTINGS_DESCRIPTION_ALLOWED", "yes")
    monkeypatch.setenv("DROM_LISTINGS_PHOTO_HOSTS", "s12.auto.drom.ru")
    monkeypatch.setenv("DROM_LISTINGS_MAX_REDIRECTS", "1")
    return live_gate


def post_import(client, owner=None, key=None, url=HYBRID):
    if owner is None:
        session = client.post("/api/session")
        assert session.status_code == 201
        owner = "Bearer " + session.json()["token"]
    return client.post("/api/cars/import", json={"url": url},
                       headers={"Authorization": owner, "Idempotency-Key": key or str(uuid4())})


def test_live_route_imports_through_core_then_uses_cache_for_other_owner(monkeypatch, db_url, live_env):
    seed(live_env)
    redirect = HYBRID.replace("/example-city/", "/")
    body = rated_hybrid().replace(HYBRID, redirect).replace("photo.example.org", "s12.auto.drom.ru").encode()
    worker(monkeypatch, [(302, {"location": redirect}), (200, {"content-type": "text/html"})], body)

    with TestClient(create_app(db_url)) as client:
        adapter = client.app.state.parser
        assert isinstance(adapter, LiveImportAdapter) and adapter.limits.max_redirects == 1
        starts = []
        actual_start = adapter.coordinator.start

        def observe(permit):
            actual_start(permit)
            starts.append(monotonic())

        monkeypatch.setattr(adapter.coordinator, "start", observe)
        session = client.post("/api/session")
        assert session.status_code == 201
        owner = "Bearer " + session.json()["token"]
        key = str(uuid4())
        created = post_import(client, owner, key)
        assert created.status_code == 201, created.json()
        listing = created.json()["listing"]
        assert listing["listing_url"] == HYBRID
        assert listing["image_url"] == "https://s12.auto.drom.ru/first.jpg"
        assert listing["image_urls"][0] == listing["image_url"]
        assert listing["characteristics"]["engine_volume_l"] == 1.835
        assert listing["market_valuation"] == 1300000
        assert listing["description_status"] == "available"
        assert listing["description"] == "Первый абзац с выделением.\n\nВторой абзац."
        assert len(starts) == 2 and starts[1] - starts[0] >= 3
        assert state(live_env)["status"] == "ready"
        assert post_import(client, owner, key).json() == created.json()
        duplicate = post_import(client, owner)
        assert duplicate.status_code == 409 and duplicate.json()["code"] == "duplicate_listing"

        worker(monkeypatch, [(-1, {})])
        another = post_import(client)
        assert another.status_code == 201
        assert another.json()["listing"] == listing
        assert len(starts) == 2

    monkeypatch.delenv("DROM_LISTINGS_DESCRIPTION_ALLOWED")
    monkeypatch.delenv("DROM_LISTINGS_PHOTO_HOSTS")
    with TestClient(create_app(db_url)) as client:
        restricted = post_import(client)
        assert restricted.status_code == 201
        restricted_listing = restricted.json()["listing"]
        assert restricted_listing["description"] is None
        assert restricted_listing["description_status"] == "unavailable"
        assert restricted_listing["image_url"] is None and restricted_listing["image_urls"] == []


@pytest.mark.parametrize(("setting", "value"), [
    ("DROM_LISTINGS_ACCESS_APPROVED", "no"),
    ("DROM_LISTINGS_HOSTS", "*.drom.ru"),
    ("DROM_LISTING_EGRESS_GENERATION", ""),
    ("DROM_LISTINGS_MAX_REDIRECTS", "4"),
    ("DROM_LISTINGS_PHOTO_HOSTS", "unknown.example"),
])
def test_invalid_live_config_preserves_api_without_transport(monkeypatch, db_url, live_env, setting, value):
    monkeypatch.setenv(setting, value)

    def forbidden(*args, **kwargs):
        pytest.fail("Broken live configuration reached the transport")

    monkeypatch.setattr("app.services.listings.live_adapter.guarded_get_html", forbidden)
    with TestClient(create_app(db_url)) as client:
        assert client.get("/openapi.json").status_code == 200
        assert not isinstance(client.app.state.parser, LiveImportAdapter)
        rejected = post_import(client)
        assert rejected.status_code == 503 and rejected.json()["code"] == "source_unavailable"


def test_live_startup_without_ready_authority_blocks_transport(monkeypatch, db_url, live_env):
    def forbidden(*args, **kwargs):
        pytest.fail("Unready Redis authority reached the transport")

    monkeypatch.setattr("app.services.listings.live_adapter.guarded_get_html", forbidden)
    with TestClient(create_app(db_url)) as client:
        assert isinstance(client.app.state.parser, LiveImportAdapter)
        assert post_import(client).status_code == 503
        assert post_import(client, url="https://auto.drom.ru/demo/990000001.html").status_code == 400
        assert post_import(client, url=HYBRID.replace("auto.", "other.")).json()["code"] == "unsupported_source"


def test_rate_limit_is_persisted_before_public_response(monkeypatch, db_url, live_env):
    seed(live_env)
    monkeypatch.setenv("DROM_LISTINGS_MAX_REDIRECTS", "0")
    worker(monkeypatch, [(429, {"retry-after": "120"})])
    with TestClient(create_app(db_url)) as client:
        response = post_import(client)
        assert response.status_code == 429
        assert response.headers["Retry-After"] == "120"
        assert response.json()["code"] == "source_rate_limited"
        assert state(live_env)["cooldown_until"] > 0
        assert state(live_env)["status"] == "ready"


def test_demo_is_default_and_never_uses_live_transport(monkeypatch, db_url):
    monkeypatch.delenv("DROM_LISTINGS_SOURCE", raising=False)

    def forbidden(*args, **kwargs):
        pytest.fail("A demo import reached the live transport")

    monkeypatch.setattr("app.services.listings.live_adapter.guarded_get_html", forbidden)
    with TestClient(create_app(db_url)) as client:
        response = post_import(client, url="https://auto.drom.ru/demo/990000001.html")
        assert response.status_code == 201
        assert response.json()["listing"]["model"] == "Camry"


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
