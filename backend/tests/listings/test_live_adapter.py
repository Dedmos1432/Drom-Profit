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
from app.services.listing_cache import ListingCache, utc
from app.services.listings.http_worker import guarded_get_html
from app.services.listings.live_adapter import LiveImportAdapter

from core_http_helpers import command
from test_listings_http_worker import worker
from test_live_parser_v1 import (
    HOSTS, HYBRID, OG_FALLBACK, PHOTO_CDN_HOSTS, cdn_photo_page, fixture, parser, rated_hybrid,
)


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
    monkeypatch.setenv("DROM_LISTINGS_PHOTO_HOSTS", "s12.auto.drom.ru,s31.auto.drom.ru")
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
    monkeypatch.delenv("DROM_LISTING_CACHE_TTL_SECONDS", raising=False)
    redirect = HYBRID.replace("/example-city/", "/")
    body = rated_hybrid(dealType=4).replace("отличная цена", "хорошая цена").replace(
        HYBRID, redirect,
    ).replace("photo.example.org", "s12.auto.drom.ru").replace(
        "Второй абзац.", "Автокредит 🚗 &#9733;.<br>Контакты https://dealer.invalid/sale",
    ).encode()
    worker(monkeypatch, [(302, {"location": redirect}), (200, {"content-type": "text/html"})], body)

    with TestClient(create_app(db_url)) as client:
        adapter = client.app.state.parser.live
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
        assert listing["image_urls"] == [listing["image_url"]]
        assert listing["characteristics"]["engine_volume_l"] == 1.835
        assert listing["market_valuation"] == 1300000
        assert listing["description_status"] == "available"
        assert listing["description"] == (
            "Первый абзац с выделением.\n\nАвтокредит 🚗 ★.\nКонтакты [контакт скрыт]"
        )
        assert client.get("/api/cars/" + created.json()["id"], headers={"Authorization": owner}).json() == created.json()
        assert len(starts) == 2 and starts[1] - starts[0] >= 3
        assert state(live_env)["status"] == "ready"
        assert post_import(client, owner, key).json() == created.json()
        duplicate = post_import(client, owner)
        assert duplicate.status_code == 409 and duplicate.json()["code"] == "duplicate_listing"

        cache = adapter.coordinator.cache
        target = adapter.canonicalize(HYBRID)
        cache_key = cache.key(target)
        record = cache.client.get(cache_key)
        envelope = json.loads(record)
        assert envelope["payload"] == listing
        assert (utc(envelope["expires_at"]) - utc(envelope["cached_at"])).total_seconds() == 1800
        before_ttl = cache.client.pttl(cache_key)
        assert 0 < before_ttl <= 1_800_000
        authority = state(live_env)

        worker(monkeypatch, [(-1, {})])
        another = post_import(client)
        assert another.status_code == 201
        assert another.json()["listing"] == listing
        assert len(starts) == 2
        assert state(live_env) == authority
        assert 0 < cache.client.pttl(cache_key) <= before_ttl
        assert cache.client.get(cache_key) == record

    monkeypatch.delenv("DROM_LISTINGS_DESCRIPTION_ALLOWED")
    monkeypatch.delenv("DROM_LISTINGS_PHOTO_HOSTS")
    with TestClient(create_app(db_url)) as client:
        restricted = post_import(client)
        assert restricted.status_code == 201
        restricted_listing = restricted.json()["listing"]
        assert restricted_listing["description"] is None
        assert restricted_listing["description_status"] == "unavailable"
        assert restricted_listing["image_url"] is None and restricted_listing["image_urls"] == []


def test_legacy_gallery_cache_hit_expires_without_changing_saved_cards(monkeypatch, db_url, live_env):
    seed(live_env)
    monkeypatch.setenv("DROM_LISTING_CACHE_TTL_SECONDS", "3")
    old_cdn = "https://photo.example.org/old-cover.jpg"
    first_approved = "https://s31.auto.drom.ru/main.jpg"
    gallery = [old_cdn, "https://s12.auto.drom.ru/skip.jpg?token=synthetic", first_approved,
               "https://s12.auto.drom.ru/extra.jpg"]
    old_parser = parser(fixture("hybrid"))
    target = old_parser.canonicalize(HYBRID)
    legacy_snapshot = old_parser.fetch_normalized(target)["listing"] | {
        "image_url": old_cdn, "image_urls": gallery,
    }

    def no_fetch(*args):
        pytest.fail("A valid legacy Redis snapshot reached the transport")

    monkeypatch.setattr("app.services.listings.live_adapter.guarded_get_html", no_fetch)
    with TestClient(create_app(db_url)) as client:
        adapter = client.app.state.parser.live
        cache = adapter.coordinator.cache
        key = cache.key(target)
        first = "Bearer " + client.post("/api/session").json()["token"]
        second = "Bearer " + client.post("/api/session").json()["token"]
        raw, expires = cache.encode(target, legacy_snapshot, cache.client.time())
        assert cache.client.set(key, raw, pxat=expires)
        authority = state(live_env)

        # Create a saved card as it was before the new photo policy.
        with monkeypatch.context() as legacy:
            legacy.setattr(adapter, "snapshot", cache.get)
            old_response = post_import(client, first)
        assert old_response.status_code == 201, old_response.text
        old_card = old_response.json()
        assert old_card["listing"]["image_urls"] == gallery
        note = command(client, {"Authorization": first}, old_card, "POST", "/notes",
                       {"title": None, "text": "Локальная заметка первого владельца"})
        assert note.status_code == 201, note.text
        old_card = note.json()

        hit = post_import(client, second)
        assert hit.status_code == 201, hit.text
        assert hit.json()["listing"]["image_urls"] == [first_approved]
        assert hit.json()["listing"]["image_url"] == first_approved
        assert hit.json()["notes"] == []
        assert client.get("/api/cars/" + old_card["id"], headers={"Authorization": second}).status_code == 404
        assert cache.client.get(key) == raw
        assert state(live_env) == authority

        deadline = monotonic() + 5
        while cache.client.pttl(key) > 0 and monotonic() < deadline:
            sleep(0.01)
        assert cache.client.pttl(key) == -2
        assert state(live_env) == authority
        assert client.get("/api/cars/" + old_card["id"], headers={"Authorization": first}).json() == old_card
        assert client.get("/api/cars/" + hit.json()["id"], headers={"Authorization": second}).json() == hit.json()

        body = fixture("hybrid").replace("photo.example.org", "s12.auto.drom.ru").encode()
        with monkeypatch.context() as after_expiry:
            # Restore the guarded worker and stub its HTTP connection.
            after_expiry.setattr("app.services.listings.live_adapter.guarded_get_html", guarded_get_html)
            worker(after_expiry, [(200, {"content-type": "text/html"})], body)
            fresh = post_import(client)
        assert fresh.status_code == 201, fresh.text
        assert fresh.json()["listing"]["image_urls"] == ["https://s12.auto.drom.ru/first.jpg"]
        assert fresh.json()["notes"] == []
        assert state(live_env)["next_start"] > authority["next_start"]
        assert json.loads(cache.client.get(key))["payload"] == fresh.json()["listing"]


@pytest.mark.parametrize(("setting", "value"), [
    ("DROM_LISTINGS_ACCESS_APPROVED", "no"),
    ("DROM_LISTINGS_HOSTS", "*.drom.ru"),
    ("DROM_LISTING_EGRESS_GENERATION", ""),
    ("DROM_LISTINGS_MAX_REDIRECTS", "4"),
    ("DROM_LISTINGS_PHOTO_HOSTS", "unknown.example"),
    ("DROM_LISTINGS_PHOTO_HOSTS", "other.auto.drom.ru"),
    ("DROM_LISTINGS_PHOTO_HOSTS", "*.auto.drom.ru"),
])
def test_invalid_live_config_preserves_api_without_transport(monkeypatch, db_url, live_env, setting, value):
    monkeypatch.setenv(setting, value)

    def forbidden(*args, **kwargs):
        pytest.fail("Broken live configuration reached the transport")

    monkeypatch.setattr("app.services.listings.live_adapter.guarded_get_html", forbidden)
    with TestClient(create_app(db_url)) as client:
        assert client.get("/openapi.json").status_code == 200
        assert not isinstance(client.app.state.parser.live, LiveImportAdapter)
        rejected = post_import(client)
        assert rejected.status_code == 503 and rejected.json()["code"] == "source_unavailable"


def test_live_startup_without_ready_authority_blocks_transport(monkeypatch, db_url, live_env):
    def forbidden(*args, **kwargs):
        pytest.fail("Unready Redis authority reached the transport")

    monkeypatch.setattr("app.services.listings.live_adapter.guarded_get_html", forbidden)
    with TestClient(create_app(db_url)) as client:
        assert isinstance(client.app.state.parser.live, LiveImportAdapter)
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


@pytest.mark.parametrize(("gallery_host", "structured_host", "thumbnails", "og_url", "expected"), [
    ("s12.auto.drom.ru", "s12.auto.drom.ru", 10, OG_FALLBACK, "https://s12.auto.drom.ru/synthetic-0.jpg"),
    ("s31.auto.drom.ru", "s31.auto.drom.ru", 6, OG_FALLBACK, "https://s31.auto.drom.ru/synthetic-0.jpg"),
    ("outside.auto.drom.ru", "s31.auto.drom.ru", 10, OG_FALLBACK, "https://s31.auto.drom.ru/structured.jpg"),
    ("s.auto.drom.ru", "s.auto.drom.ru", 6, OG_FALLBACK, OG_FALLBACK),
    ("s31.auto.drom.ru.other.example", "s.auto.drom.ru", 6, None, None),
])
def test_live_photo_cdn_survives_cache_and_saved_card(
    monkeypatch, db_url, live_env, gallery_host, structured_host, thumbnails, og_url, expected,
):
    seed(live_env)
    monkeypatch.setenv("DROM_LISTINGS_PHOTO_HOSTS", ",".join(PHOTO_CDN_HOSTS.entries))
    page = cdn_photo_page(gallery_host, structured_host, thumbnail_count=thumbnails, og_url=og_url)
    worker(monkeypatch, [(200, {"content-type": "text/html"})], page.encode())
    with TestClient(create_app(db_url)) as client:
        owner = "Bearer " + client.post("/api/session").json()["token"]
        created = post_import(client, owner)
        assert created.status_code == 201
        car = created.json()
        listing = car["listing"]
        assert listing["image_url"] == expected
        assert listing["image_urls"] == ([expected] if expected else [])
        assert client.get("/api/cars/" + car["id"], headers={"Authorization": owner}).json() == car

        adapter = client.app.state.parser.live
        cache = adapter.coordinator.cache
        target = adapter.canonicalize(HYBRID)
        assert cache.get(target) == listing
        saved = cache.client.get(cache.key(target))
        gate_before_hit = state(live_env)

        worker(monkeypatch, [(-1, {})])
        cached = post_import(client)
        assert cached.status_code == 201
        assert cached.json()["listing"] == listing
        assert cache.client.get(cache.key(target)) == saved
        assert state(live_env) == gate_before_hit
