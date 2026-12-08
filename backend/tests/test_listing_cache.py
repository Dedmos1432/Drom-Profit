"""Contract checks against the isolated Compose Redis and PostgreSQL."""

import json
import logging
import os
from dataclasses import replace
from time import monotonic, sleep
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from redis.exceptions import NoPermissionError
from sqlalchemy import text

from app.infra_health import check_redis
from app.main import create_app
from app.redis_connection import CacheUnavailable, RedisSettings
from app.services.demo_adapter import DemoParser
from app.services.listing_cache import MAX_BYTES, ListingCache, utc
from core_http_helpers import SNAPSHOTS, command_headers, import_car


@pytest.fixture
def redis_settings(monkeypatch):
    file = os.environ.get("DROM_TEST_REDIS_URL_FILE")
    if not file:
        pytest.skip("Requires the isolated Compose Redis")
    monkeypatch.setenv("DROM_REDIS_URL_FILE", file)
    monkeypatch.setenv("DROM_REDIS_NAMESPACE", f"test-{uuid4().hex}")
    monkeypatch.setenv("DROM_LISTING_CACHE_TTL_SECONDS", "30")
    return RedisSettings.from_env()


@pytest.fixture
def cache(redis_settings):
    if os.environ.get("DROM_TEST_REDIS_EXPECT_DOWN") == "1":
        pytest.skip("Requires a running Redis")
    with redis_settings.connect() as client:
        value = ListingCache(client, redis_settings)
        assert value.ready()
        yield value


def target():
    return DemoParser().canonicalize(SNAPSHOTS[0]["listing_url"])


def test_ttl_namespaces_and_timestamps(cache):
    identity = target()
    snapshot = SNAPSHOTS[0]
    assert cache.get(identity) is None
    cache.put(identity, snapshot)
    key = cache.key(identity)
    assert key == f"drom:listing:{cache.settings.namespace}:demo:drom:990000001:v1"
    before = cache.client.getrange(key, 0, MAX_BYTES)
    record = json.loads(before)
    assert (utc(record["expires_at"]) - utc(record["cached_at"])).total_seconds() == 30
    assert record["fetched_at"] == record["payload"]["fetched_at"] == snapshot["fetched_at"]
    before_ttl = cache.client.pttl(key)
    assert 0 < before_ttl <= 30_000
    assert cache.get(identity) == snapshot
    assert 0 < cache.client.pttl(key) <= before_ttl
    assert cache.client.getrange(key, 0, MAX_BYTES) == before
    assert cache.get(identity | {"provider_mode": "live"}) is None
    assert ListingCache(cache.client, replace(cache.settings, namespace="test-other")).get(identity) is None
    with pytest.raises(NoPermissionError):
        cache.client.set("drom:users:test:record", "must be refused", ex=30)


def test_redis_settings_default_timeouts_and_redaction(redis_settings, monkeypatch):
    for name in ("DROM_REDIS_CONNECT_TIMEOUT_MS", "DROM_REDIS_COMMAND_TIMEOUT_MS", "DROM_LISTING_CACHE_TTL_SECONDS"):
        monkeypatch.delenv(name, raising=False)
    settings = RedisSettings.from_env()
    assert (settings.connect_ms, settings.command_ms, settings.ttl_seconds) == (250, 500, 1800)
    assert "redis://" not in repr(settings)
    monkeypatch.setenv("DROM_REDIS_COMMAND_TIMEOUT_MS", "0")
    with pytest.raises(ValueError, match="Invalid DROM_REDIS_COMMAND_TIMEOUT_MS"):
        RedisSettings.from_env()


def test_corrupt_stale_and_incompatible_entries_are_misses(cache, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error.listing_cache")
    identity = target()
    key = cache.key(identity)
    cache.put(identity, SNAPSHOTS[0])
    valid = json.loads(cache.client.getrange(key, 0, MAX_BYTES))
    cases = [
        b"{", b'{"value":1e9999999999999999999999}', b"x" * (MAX_BYTES + 1),
        json.dumps(valid | {"schema_version": 2}),
        json.dumps(valid | {"schema_version": True}),
        json.dumps(valid | {"canonical_url": SNAPSHOTS[1]["listing_url"]}),
        json.dumps(valid | {"environment": "unrelated"}),
        json.dumps(valid | {"provider_mode": "live"}),
        json.dumps(valid | {"expires_at": valid["cached_at"]}),
        json.dumps(valid | {"fetched_at": "2020-01-01T00:00:00Z"}),
        json.dumps(valid | {"payload": valid["payload"] | {"listing_id": "990000002"}}),
        json.dumps(valid | {"payload": valid["payload"] | {"price": "2300000"}}),
        json.dumps(valid | {"payload": valid["payload"] | {"description_status": "available", "description": None}}),
        json.dumps(valid | {"payload": valid["payload"] | {"brand": "\x00"}}),
    ]
    for bad in cases:
        cache.client.set(key, bad, ex=30)
        assert cache.get(identity) is None
    cache.client.set(key, json.dumps(valid))
    assert cache.get(identity) is None
    assert caplog.text.count("outcome=invalid_miss") == len(cases) + 1
    assert "990000001" not in caplog.text
    cache.put(identity, SNAPSHOTS[0])
    assert cache.get(identity) == SNAPSHOTS[0]


def test_redis_expiration(cache):
    short = ListingCache(cache.client, replace(cache.settings, ttl_seconds=1))
    identity = target()
    short.put(identity, SNAPSHOTS[0])
    assert short.get(identity) == SNAPSHOTS[0]
    deadline = monotonic() + 2
    while short.client.pttl(short.key(identity)) >= 0 and monotonic() < deadline:
        sleep(0.02)
    assert short.client.pttl(short.key(identity)) == -2
    assert short.get(identity) is None


def test_http_cache_hit_miss_and_refresh(db_url, sql_engine, cache, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error.listing_cache")

    class FixtureParser(DemoParser):
        calls = 0

        def fetch_normalized(self, identity):
            self.calls += 1
            return super().fetch_normalized(identity)

    parser = FixtureParser()
    with TestClient(create_app(db_url, importer=parser)) as client:
        def owner():
            return {"Authorization": f"Bearer {client.post('/api/session').json()['token']}"}

        first_owner = owner()
        first = import_car(client, first_owner)
        second = import_car(client, owner())
        assert first["listing"] == second["listing"] == SNAPSHOTS[0] and parser.calls == 1
        parser.index[(target()["listing_id"], target()["canonical_url"])] = SNAPSHOTS[0] | {"price": 123_456}
        cache.client.set(cache.key(target()), b"bad envelope", ex=30)
        updated = import_car(client, owner())
        assert updated["listing"]["price"] == 123_456 and parser.calls == 2
        assert client.get("/api/cars", headers=first_owner).json() == [first]
        assert cache.get(target()) == updated["listing"]
        missing = client.post("/api/cars/import", headers=command_headers(first_owner),
                              json={"url": "https://auto.drom.ru/demo/990000007.html"})
        assert missing.status_code == 404
        assert cache.get(DemoParser().canonicalize("https://auto.drom.ru/demo/990000007.html")) is None
    assert "outcome=miss" in caplog.text and "outcome=hit" in caplog.text and "outcome=invalid_miss" in caplog.text
    with sql_engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM operation_replays")) == 3


def test_saved_data_replay_and_demo_when_redis_is_stopped(db_url, redis_settings, monkeypatch, caplog):
    if os.environ.get("DROM_TEST_REDIS_EXPECT_DOWN") != "1":
        pytest.skip("Run with redis-test stopped")
    caplog.set_level(logging.INFO, logger="uvicorn.error.listing_cache")
    assert not redis_is_ready()
    key = str(uuid4())
    with TestClient(create_app(db_url)) as demo:
        owner = {"Authorization": f"Bearer {demo.post('/api/session').json()['token']}"}
        first = import_car(demo, owner, key=key)
    assert "outcome=redis_fault" in caplog.text
    caplog.clear()
    monkeypatch.setenv("DROM_LISTINGS_SOURCE", "live")
    monkeypatch.setenv("DROM_LISTINGS_ACCESS_APPROVED", "yes")
    monkeypatch.setenv("DROM_LISTINGS_HOSTS", "auto.drom.ru")
    monkeypatch.setenv("DROM_LISTING_EGRESS_SCOPE", "r1-redis-off")
    monkeypatch.setenv("DROM_LISTING_EGRESS_GENERATION", "r1-redis-off")
    with TestClient(create_app(db_url)) as live:
        assert live.get("/api/cars", headers=owner).json() == [first]
        assert import_car(live, owner, key=key) == first
        failed = live.post("/api/cars/import", headers=command_headers(owner),
                           json={"url": "https://auto.drom.ru/example/synthetic/990199001.html"})
        assert failed.status_code == 503 and failed.json()["code"] == "source_unavailable"
        assert "ранее добавленными" in failed.json()["message"]
    assert "redis_fault" in caplog.text


def redis_is_ready():
    try:
        return check_redis()
    except CacheUnavailable:
        return False
