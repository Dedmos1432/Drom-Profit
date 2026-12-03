import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from core_http_helpers import SNAPSHOTS, command, command_headers, import_car
from test_core_demo_domain_http import SyntheticParser


@pytest.mark.parametrize("group,field,payload", [
    ("notes", "text", {"title": None, "text": "  Осмотр  "}),
    ("benefits", "title", {"title": "Резина", "amount": 0}),
    ("expenses", "title", {"title": "Осмотр", "amount": 0}),
])
def test_nonblank_user_fields_on_create_and_update(client, headers, group, field, payload):
    car = import_car(client, headers)
    path = "/" + group
    invalid = command(client, headers, car, "POST", path, payload | {field: " \t\n"})
    assert invalid.status_code == 422
    saved = command(client, headers, car, "POST", path, payload)
    assert saved.status_code == 201 and saved.json()[group][0][field] == payload[field]
    car = saved.json()
    item = car[group][0]
    invalid = command(client, headers, car, "PUT", f"{path}/{item['id']}", payload | {field: "\u00a0"})
    assert invalid.status_code == 422
    assert client.get(f"/api/cars/{car['id']}", headers=headers).json() == car


@pytest.mark.parametrize("fields", [
    {"brand": " "}, {"model": "\t"}, {"fetched_at": "2025-01-02T12:34Z"},
    {"fetched_at": "2025-02-29T00:00:00Z"}, {"fetched_at": "2025-01-02T12:34:56+03:00"},
    {"market_valuation": 0}, {"market_valuation": "1"}, {"market_valuation": 10**12 + 1},
])
def test_invalid_normalized_fields_rejected_at_import(db_url, fields):
    snapshot = SNAPSHOTS[0] | fields
    with TestClient(create_app(db_url, importer=SyntheticParser(snapshot))) as client:
        owner = {"Authorization": "Bearer " + client.post("/api/session").json()["token"]}
        result = client.post("/api/cars/import", headers=command_headers(owner),
                             json={"url": snapshot["listing_url"]})
        assert result.status_code == 502 and result.json()["code"] == "source_invalid_response"
        assert client.get("/api/cars", headers=owner).json() == []


@pytest.mark.parametrize("price", [None, 0, -1, 1.0, "1", True, 10**12 + 1])
def test_invalid_snapshot_price_requires_valid_source_price(db_url, price):
    parser = SyntheticParser(SNAPSHOTS[0] | {"price": price})
    with TestClient(create_app(db_url, importer=parser)) as client:
        owner = {"Authorization": "Bearer " + client.post("/api/session").json()["token"]}
        result = client.post("/api/cars/import", headers=command_headers(owner),
                             json={"url": SNAPSHOTS[0]["listing_url"]})
        assert result.status_code == 422 and result.json()["code"] == "missing_price"
        assert client.get("/api/cars", headers=owner).json() == []


def test_fractional_fetch_time_matches_persisted_projection(db_url):
    snapshot = SNAPSHOTS[0] | {"fetched_at": "2024-02-29T12:34:00.1Z"}
    with TestClient(create_app(db_url, importer=SyntheticParser(snapshot))) as client:
        owner = {"Authorization": "Bearer " + client.post("/api/session").json()["token"]}
        imported = import_car(client, owner)
        assert imported["listing"]["fetched_at"] == "2024-02-29T12:34:00.100000Z"
        assert client.get(f"/api/cars/{imported['id']}", headers=owner).json() == imported
