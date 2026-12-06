from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from uuid import uuid4

import anyio
import fastapi.routing
import pytest
from fastapi.testclient import TestClient

from app import domain
from app.main import create_app
from app.services.demo_adapter import DemoParser
from core_http_helpers import SNAPSHOTS, command, command_headers, import_car


@pytest.fixture
def one_connection(monkeypatch):
    monkeypatch.setenv("DROM_DB_POOL_SIZE", "1")
    monkeypatch.setenv("DROM_DB_MAX_OVERFLOW", "0")


@pytest.mark.parametrize("as_list", [False, True], ids=["detail", "list"])
def test_slow_read_serialization_leaves_pool_available(one_connection, client, headers, monkeypatch, as_list):
    car = import_car(client, headers)
    path = "/api/cars" if as_list else f"/api/cars/{car['id']}"
    expected = [car] if as_list else car
    reached, release = Event(), Event()
    original = fastapi.routing.serialize_response

    async def serialize(*args, **kwargs):
        response = kwargs.get("response_content")
        if response == expected:
            reached.set()
            assert await anyio.to_thread.run_sync(release.wait, 8)
        return await original(*args, **kwargs)

    monkeypatch.setattr(fastapi.routing, "serialize_response", serialize)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(client.get, path, headers=headers)
        try:
            assert reached.wait(5)
            assert client.app.state.engine.pool.checkedout() == 0
            assert client.post("/api/session").status_code == 201
            assert not pending.done()
        finally:
            release.set()
        assert pending.result(timeout=5).json() == expected


@pytest.mark.parametrize("group,body", [
    ("expenses", {"title": "Synthetic", "amount": 100}),
    ("benefits", {"title": "Synthetic", "amount": 0}),
    ("notes", {"title": None, "text": "Synthetic"}),
])
def test_noop_and_replay_release_connection_before_serialization(client, headers, monkeypatch, group, body):
    engine = client.app.state.engine
    car = import_car(client, headers)
    saved = command(client, headers, car, "POST", "/" + group, body)
    assert saved.status_code == 201
    car = saved.json()
    original = fastapi.routing.serialize_response

    async def serialize(*args, **kwargs):
        assert engine.pool.checkedout() == 0
        return await original(*args, **kwargs)

    monkeypatch.setattr(fastapi.routing, "serialize_response", serialize)
    key = str(uuid4())
    path = f"/{group}/{car[group][0]['id']}"
    for _ in range(2):
        result = command(client, headers, car, "PUT", path, body, key)
        assert result.status_code == 200 and result.json() == car


def test_read_connection_recovers_after_exception(one_connection, db_url, monkeypatch):
    with TestClient(create_app(db_url), raise_server_exceptions=False) as client:
        auth = {"Authorization": "Bearer " + client.post("/api/session").json()["token"]}
        car = import_car(client, auth)

        def fail(*_args):
            raise RuntimeError("Injected calculation failure")

        with monkeypatch.context() as patch:
            patch.setattr(domain, "refresh", fail)
            failed = client.get("/api/cars", headers=auth)
            assert failed.status_code == 500 and failed.json()["code"] == "internal_error"
        assert client.app.state.engine.pool.checkedout() == 0
        assert client.get("/api/cars", headers=auth).json() == [car]


def test_pool_recovers_when_connection_becomes_available(one_connection, client, monkeypatch):
    engine = client.app.state.engine
    monkeypatch.setattr(engine.pool, "_timeout", .1)
    with engine.connect():
        failed = client.post("/api/session")
        assert failed.status_code == 500 and failed.json()["code"] == "internal_error"
    assert engine.pool.checkedout() == 0
    assert client.post("/api/session").status_code == 201


def test_parallel_slow_imports_leave_database_available(one_connection, db_url):
    ready, release = Event(), Event()
    counter = Lock()
    count = len(SNAPSHOTS)

    class SlowSource(DemoParser):
        entered = 0

        def fetch_normalized(self, target):
            with counter:
                self.entered += 1
                if self.entered == count:
                    ready.set()
            assert release.wait(timeout=10)
            return super().fetch_normalized(target)

    with TestClient(create_app(db_url, importer=SlowSource())) as client:
        headers = {"Authorization": "Bearer " + client.post("/api/session").json()["token"]}
        with ThreadPoolExecutor(max_workers=count) as pool:
            pending = [pool.submit(client.post, "/api/cars/import", headers=command_headers(headers),
                                   json={"url": snapshot["listing_url"]}) for snapshot in SNAPSHOTS]
            try:
                assert ready.wait(5)
                assert client.app.state.engine.pool.checkedout() == 0
                assert client.get("/api/cars", headers=headers).json() == []
            finally:
                release.set()
            assert [item.result(timeout=5).status_code for item in pending] == [201] * count
        assert client.app.state.engine.pool.checkedout() == 0


def test_readiness_requires_loopback_and_expected_alembic_head(client, monkeypatch):
    assert client.get("/healthz").status_code == 404

    app = client.app
    probe = TestClient(app, client=("127.0.0.1", 50000))
    assert probe.get("/healthz").status_code == 204
    assert app.state.engine.pool.checkedout() == 0

    monkeypatch.setattr(app.state, "alembic_head", "unexpected_test_head")
    assert probe.get("/healthz").status_code == 503
    assert app.state.engine.pool.checkedout() == 0
