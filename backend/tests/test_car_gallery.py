"""Immutable galleries supplied by the Parser–Core snapshot."""

import pytest
from fastapi.testclient import TestClient

from app.formats import IMAGE_COUNT_LIMIT, IMAGE_URL_LIMIT
from app.main import create_app
from core_http_helpers import SNAPSHOTS, command, command_headers
from test_core_demo_domain_http import SyntheticParser

FRONT = "https://images.example.test/car/front.jpg"
REAR = "https://images.example.test/car/rear.jpg"


def submit(client):
    owner = {"Authorization": "Bearer " + client.post("/api/session").json()["token"]}
    response = client.post("/api/cars/import", headers=command_headers(owner),
                           json={"url": SNAPSHOTS[0]["listing_url"]})
    return owner, response


@pytest.mark.parametrize("gallery", [[], [REAR, FRONT], [f"{FRONT}?n={n}" for n in range(IMAGE_COUNT_LIMIT)]])
def test_valid_gallery_persists_in_import_list_and_detail(db_url, gallery):
    fields = {"image_url": gallery[0] if gallery else None, "image_urls": gallery}
    with TestClient(create_app(db_url, importer=SyntheticParser(SNAPSHOTS[0] | fields))) as client:
        owner, response = submit(client)
        assert response.status_code == 201, response.text
        car = response.json()
        assert {field: car["listing"][field] for field in fields} == fields
        assert client.get("/api/cars", headers=owner).json() == [car]
        assert client.get(f"/api/cars/{car['id']}", headers=owner).json() == car
        edited = command(client, owner, car, "PUT", "/overrides/year", {"value": 2014})
        assert edited.status_code == 200 and edited.json()["listing"] == car["listing"]


@pytest.mark.parametrize("fields", [
    {"image_url": FRONT, "image_urls": []},
    {"image_url": REAR, "image_urls": [FRONT]},
    {"image_url": None, "image_urls": [FRONT]},
    {"image_url": FRONT, "image_urls": [FRONT, FRONT]},
    {"image_urls": None}, {"image_urls": [None]},
    {"image_urls": [f"{FRONT}?n={n}" for n in range(IMAGE_COUNT_LIMIT + 1)]},
    *[{"image_url": url, "image_urls": [url]} for url in (
        FRONT + "a" * IMAGE_URL_LIMIT, "file:///tmp/photo.jpg", "javascript:void(0)",
        "http://images.example.test/photo.jpg", "https://127.0.0.1/photo.jpg",
        "https://dev.localhost/photo.jpg", "/assets/demo.jpg", "https://images.example.test/%xx",
    )],
])
def test_invalid_gallery_cannot_create_car(db_url, fields):
    with TestClient(create_app(db_url, importer=SyntheticParser(SNAPSHOTS[0] | fields))) as client:
        owner, response = submit(client)
        assert response.status_code == 502 and response.json()["code"] == "source_invalid_response"
        assert client.get("/api/cars", headers=owner).json() == []
