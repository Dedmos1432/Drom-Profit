"""R1 mode and fallback acceptance over the real FastAPI/PG/Redis entry points."""

from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.demo_adapter import DEMO_ALIASES
from app.services.listings import http_worker
from core_http_helpers import SNAPSHOTS, command_headers
from test_redis_egress import gate, settings


LIVE = "https://auto.drom.ru/example-city/example/hybrid/990100001.html"
DEMO = SNAPSHOTS[0]["listing_url"]
FIXTURE = Path(__file__).parent / "listings/samples/synthetic_live_hybrid.html"


def new_owner(client):
    return {"Authorization": f"Bearer {client.post('/api/session').json()['token']}"}


def send(client, owner, url, key=None):
    return client.post("/api/cars/import", json={"url": url}, headers=command_headers(owner, key=key))


def configure(monkeypatch, mode, gate=None):
    monkeypatch.setenv("DROM_LISTINGS_SOURCE", mode)
    if gate is None:
        monkeypatch.setenv("DROM_LISTINGS_ACCESS_APPROVED", "no")
        monkeypatch.delenv("DROM_REDIS_URL_FILE", raising=False)
        monkeypatch.delenv("DROM_REDIS_URL", raising=False)
    else:
        monkeypatch.setenv("DROM_LISTINGS_ACCESS_APPROVED", "yes")
        monkeypatch.setenv("DROM_LISTINGS_HOSTS", "auto.drom.ru")
        monkeypatch.setenv("DROM_LISTING_EGRESS_SCOPE", gate.policy.scope)
        monkeypatch.setenv("DROM_LISTING_EGRESS_GENERATION", gate.policy.generation)


def synthetic(monkeypatch, *, private_dns=False, limited=False):
    dns = "192.168.11.27" if private_dns else "93.184.216.34"
    reply = (429, {"retry-after": "13"}, b"") if limited else (
        200, {"content-type": "text/html; charset=utf-8"}, FIXTURE.read_bytes()
    )
    snippet = f"""
from app.services.listings import safe_http
import socket
socket.getaddrinfo=lambda *a, **k: [(0, 0, 0, '', ({dns!r}, 443))]
def transport(*args, before_send):
    assert not {private_dns!r}
    before_send()
    status, headers, body = {reply!r}
    return safe_http.RawResponse(status, headers, iter((body,)))
safe_http.socket_transport = transport
"""
    monkeypatch.setattr(http_worker, "_WORKER_CODE",
                        http_worker._WORKER_CODE.removesuffix("main()") + f"exec({snippet!r}); main()")


@pytest.mark.parametrize("mode,status,required_text", [
    ("demo", 400, "демонстрационном режиме"), ("showcase", 503, "временно недоступен"),
])
def test_closed_modes_keep_demo_independent_of_redis(db_url, monkeypatch, mode, status, required_text):
    configure(monkeypatch, mode)
    with TestClient(create_app(db_url)) as client:
        owner = new_owner(client)
        denied = send(client, owner, LIVE)
        assert denied.status_code == status and required_text in denied.json()["message"]
        for snapshot in SNAPSHOTS:
            response = send(client, owner, snapshot["listing_url"])
            assert response.status_code == 201 and response.json()["listing"] == snapshot
            assert snapshot["description_status"] == "available" and len(snapshot["image_urls"]) == 1
            assert snapshot["image_url"].startswith("https://assets.example.test/demo/vehicles/")
        for alias, target in DEMO_ALIASES.items():
            reply = send(client, owner, f"https://auto.drom.ru/demo/{alias}.html")
            assert (reply.status_code, reply.json()["code"]) == (409, "duplicate_listing"), target
        not_found = send(client, owner, "https://auto.drom.ru/demo/999.html")
        assert not_found.status_code == 404 and "Демонстрационное" in not_found.json()["message"]
        assert len(client.get("/api/cars", headers=owner).json()) == 6
        assert client.get("/api/cars", headers=new_owner(client)).json() == []


@pytest.mark.parametrize("mode", ["live", "drom"])
def test_live_only_rejects_demo_before_startup_approval(db_url, monkeypatch, mode):
    configure(monkeypatch, mode)
    with TestClient(create_app(db_url)) as client:
        owner = new_owner(client)
        for url in (DEMO, "https://auto.drom.ru/demo/999.html"):
            response = send(client, owner, url)
            assert response.status_code == 400
            assert "Демонстрационные объявления недоступны" in response.json()["message"]
        assert send(client, owner, LIVE).status_code == 503


def test_showcase_mixed_snapshots_duplicate_and_ownership(db_url, monkeypatch, gate):
    configure(monkeypatch, "showcase", gate)
    synthetic(monkeypatch)
    with TestClient(create_app(db_url)) as client:
        owner = new_owner(client)
        live = send(client, owner, LIVE)
        assert live.status_code == 201, live.text
        authority = gate.client.get(gate.keys[0])
        key = str(uuid4())
        demo = send(client, owner, DEMO, key)
        assert demo.status_code == 201
        assert gate.client.get(gate.keys[0]) == authority
        assert send(client, owner, DEMO, key).json() == demo.json()
        assert send(client, owner, LIVE).status_code == 409
        # The existing PostgreSQL identity excludes provider_mode. Numeric
        # demo IDs are reserved before touching Redis or the worker.
        reserved = send(client, owner, LIVE.replace("990100001", SNAPSHOTS[0]["listing_id"]))
        assert reserved.status_code == 400
        assert gate.client.get(gate.keys[0]) == authority
        mine = client.get("/api/cars", headers=owner).json()
        assert {car["listing"]["listing_url"] for car in mine} == {DEMO, LIVE}
        assert client.get("/api/cars", headers=new_owner(client)).json() == []


def test_showcase_private_dns_then_demo(db_url, monkeypatch, gate, caplog):
    configure(monkeypatch, "showcase", gate)
    synthetic(monkeypatch, private_dns=True)
    caplog.set_level("INFO", logger="uvicorn.error.listing_import")
    before = gate.client.get(gate.keys[0])
    with TestClient(create_app(db_url)) as client:
        owner = new_owner(client)
        denied = send(client, owner, LIVE)
        assert denied.status_code == 503 and "VPN" in denied.json()["message"]
        assert "192.168.11.27" not in denied.text and "192.168.11.27" not in caplog.text
        assert "reason=source_dns_non_public_ip" in caplog.text
        assert gate.client.get(gate.keys[0]) == before
        assert gate.client.get(gate.keys[1]) is None
        assert send(client, owner, DEMO).status_code == 201


def test_showcase_cooldown_does_not_block_demo(db_url, monkeypatch, gate):
    configure(monkeypatch, "showcase", gate)
    synthetic(monkeypatch, limited=True)
    with TestClient(create_app(db_url)) as client:
        owner = new_owner(client)
        limited = send(client, owner, LIVE)
        assert limited.status_code == 429 and limited.headers["Retry-After"] == "13"
        cooldown = gate.client.get(gate.keys[0])
        assert send(client, owner, DEMO).status_code == 201
        assert gate.client.get(gate.keys[0]) == cooldown
        blocked = send(client, owner, LIVE.replace("990100001", "990100002"))
        assert blocked.status_code == 429 and 0 < int(blocked.headers["Retry-After"]) <= 13
