"""URL validation and the boundary at which external import stays disabled."""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.demo_adapter import DemoParser
from contract_http_helpers import validate_response
from core_http_helpers import SNAPSHOTS, command_headers

URL = SNAPSHOTS[0]["listing_url"]


@pytest.mark.parametrize(("url", "status", "code"), [
    (URL.replace("auto.drom.ru", "AUTO.DROM.RU"), 201, None),
    (URL.replace("https://", "http://"), 400, "invalid_url"),
    (URL.replace("auto.drom.ru", "auto.drom.ru:443"), 400, "invalid_url"),
    (URL.replace("auto.drom.ru", "user@auto.drom.ru"), 400, "invalid_url"),
    ("https://auto.drom.ru/", 400, "invalid_url"),
    ("https://auto.drom.ru/demo/", 400, "invalid_url"),
    (URL.removesuffix(".html"), 400, "invalid_url"),
    (URL + "?ref=%xx", 400, "invalid_url"),
])
def test_demo_url_matrix(client, headers, url, status, code):
    response = client.post("/api/cars/import", headers=command_headers(headers), json={"url": url})
    assert response.status_code == status, response.text
    if code is None:
        assert response.json()["listing"] == SNAPSHOTS[0]
    else:
        assert response.json()["code"] == code
        assert client.get("/api/cars", headers=headers).json() == []


@pytest.mark.parametrize("body", [{}, {"url": 42}], ids=["missing-url", "numeric-url"])
def test_import_rejects_invalid_request_body(db_url, body):
    class UnusedSource(DemoParser):
        def canonicalize(self, _url):
            pytest.fail("An invalid import request reached the provider")

    with TestClient(create_app(db_url, importer=UnusedSource())) as client:
        owner = {"Authorization": "Bearer " + client.post("/api/session").json()["token"]}
        response = client.post("/api/cars/import", headers=command_headers(owner), json=body)
        assert (response.status_code, response.json()["code"]) == (422, "validation_error")
        validate_response("importCar", 422, response.headers, response.json())
        assert client.get("/api/cars", headers=owner).json() == []


@pytest.mark.parametrize("url,status,code", [
    (URL, 400, "unsupported_source"),
    ("https://auto.drom.ru/toyota/camry/12345678.html", 503, "source_unavailable"),
])
def test_live_import_never_calls_unintegrated_provider(db_url, monkeypatch, url, status, code):
    monkeypatch.setenv("DROM_LISTINGS_SOURCE", "live")

    class ForbiddenSource(DemoParser):
        def canonicalize(self, _url):
            pytest.fail("Live request reached an unintegrated provider")

    with TestClient(create_app(db_url, importer=ForbiddenSource())) as client:
        owner = {"Authorization": "Bearer " + client.post("/api/session").json()["token"]}
        result = client.post("/api/cars/import", headers=command_headers(owner), json={"url": url})
        assert (result.status_code, result.json()["code"]) == (status, code)
        assert client.get("/api/cars", headers=owner).json() == []
