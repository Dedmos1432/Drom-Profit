"""Public HTTP coverage for demo import, domain records and economic examples."""

import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import create_app
from app.services.demo_adapter import DemoParser
from core_http_helpers import SNAPSHOTS, command, command_headers, economic_fixture_v2, import_car


def fixture(name):
    return json.loads((Path(__file__).resolve().parents[2] / "shared/fixtures" / f"{name}.json").read_text())


CLEAN = economic_fixture_v2(fixture("import-clean-partial"))
EXAMPLES = [economic_fixture_v2(detail) for detail in fixture("comparison-six")]
NEGATIVE = economic_fixture_v2(fixture("negative-total"))


class Car:
    def __init__(self, client, owner, detail):
        self.client, self.owner, self.detail = client, owner, detail

    def request(self, method, path, body=None, **options):
        return command(self.client, self.owner, self.detail, method, path, body, **options)

    def change(self, method, path, body=None, *, status=200, token=None):
        response = self.request(method, path, body, token=token)
        assert response.status_code == status, response.text
        self.detail = response.json()
        self.assert_saved()
        return self.detail

    def assert_saved(self):
        assert self.client.get("/api/cars/" + self.detail["id"], headers=self.owner).json() == self.detail


def test_six_demo_snapshots_and_canonical_duplicate(client, headers, sql_engine):
    assert client.get("/api/cars", headers=headers).json() == []
    cars = []
    for snapshot in SNAPSHOTS:
        key = str(uuid4())
        body = {"url": snapshot["listing_url"] + "?ref=demo#test"}
        auth = command_headers(headers, key=key)
        response = client.post("/api/cars/import", headers=auth, json=body)
        assert response.status_code == 201, response.text
        car = response.json()
        price = snapshot["price"]
        expected = CLEAN | {
            "id": car["id"], "created_at": car["created_at"], "listing": snapshot,
            "effective_characteristics": snapshot["characteristics"],
            "economy": CLEAN["economy"] | {
                name: price for name in ("listing_price", "purchase_price", "acquisition_cost", "comparison_total", "target_purchase_price")
            },
        }
        assert car == expected
        retry = client.post("/api/cars/import", headers=auth, json=body)
        assert retry.status_code == 201 and retry.json() == car
        duplicate = client.post("/api/cars/import", headers=command_headers(headers),
                                json={"url": snapshot["listing_url"]})
        assert (duplicate.status_code, duplicate.json()["code"]) == (409, "duplicate_listing")
        cars.append(car)
    assert client.get("/api/cars", headers=headers).json() == cars
    with sql_engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM import_operation_leases")) == 0
        assert conn.scalar(text("SELECT count(*) FROM operation_replays")) == len(SNAPSHOTS)


@pytest.mark.parametrize("url,code,status", [
    ("https://auto.drom.ru/demo/099000001.html", "invalid_url", 400),
    ("https://example.test/demo/990000001.html", "unsupported_source", 400),
    ("https://auto.drom.ru/demo/990000007.html", "listing_unavailable", 404),
])
def test_demo_typed_failures(client, headers, url, code, status):
    reply = client.post("/api/cars/import", headers=command_headers(headers), json={"url": url})
    assert (reply.status_code, reply.json()["code"]) == (status, code)
    assert client.get("/api/cars", headers=headers).json() == []


class SyntheticParser(DemoParser):
    def __init__(self, snapshot, transform=lambda result: result):
        self.index = {(snapshot["listing_id"], snapshot["listing_url"]): snapshot}
        self.transform = transform

    def fetch_normalized(self, target):
        return self.transform(super().fetch_normalized(target))


@pytest.mark.parametrize("transform,status,code", [
    (lambda _: None, 502, "source_invalid_response"),
    (lambda _: {"kind": "failure", "code": "missing_price"}, 422, "missing_price"),
    (lambda r: r | {"listing": r["listing"] | {"listing_id": "990000002"}}, 502, "source_identity_mismatch"),
    (lambda r: r | {"listing": r["listing"] | {"description_status": "available", "description": " "}},
     502, "source_invalid_response"),
    (lambda r: r | {"listing": r["listing"] | {"description_status": "absent", "description": "Unexpected"}}, 502, "source_invalid_response"),
    (lambda r: r | {"listing": r["listing"] | {
        "characteristics": r["listing"]["characteristics"] | {"engine_volume_l": 1.2345}
    }}, 502, "source_invalid_response"),
])
def test_parser_injection_validates_before_persisting(db_url, sql_engine, transform, status, code):
    parser = SyntheticParser(SNAPSHOTS[0], transform)
    with TestClient(create_app(db_url, importer=parser)) as client:
        owner = {"Authorization": "Bearer " + client.post("/api/session").json()["token"]}
        reply = client.post("/api/cars/import", headers=command_headers(owner), json={"url": SNAPSHOTS[0]["listing_url"]})
        assert (reply.status_code, reply.json()["code"]) == (status, code)
        assert client.get("/api/cars", headers=owner).json() == []
    with sql_engine.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM import_operation_leases")) == 0
        assert conn.scalar(text("SELECT count(*) FROM operation_replays")) == 0


def test_override_vectors_over_http(client, headers):
    car = Car(client, headers, import_car(client, headers))
    original = car.detail["listing"]
    for case in fixture("override-vectors"):
        field, body = case["field"], case["body"]
        path = "/overrides/" + field
        if case["case"] == "future_year":
            body = body | {"value": datetime.now(timezone.utc).year + 1}
        if not case["accepted"]:
            response = car.request("PUT", path, body)
            assert response.status_code == 422, (case["case"], response.text)
            car.assert_saved()
            continue
        car.change("PUT", path, body | {"comment": "previous"})
        updated = car.change("PUT", path, body)
        assert updated["overrides"] == [{"field": field, "value": body["value"], "comment": body.get("comment")}]
        assert updated["effective_characteristics"][field] == body["value"]
        if field == "engine_volume_l":
            assert isinstance(updated["effective_characteristics"][field], float)
        restored = car.change("DELETE", path)
        assert restored["effective_characteristics"] == original["characteristics"]
        assert restored["listing"] == original


def populate_economy(car, expected):
    def fields(row, *names):
        return {name: row[name] for name in names}

    defect_ids = {}
    for row in expected["defects"]:
        current = car.change("POST", "/defects", fields(row, "title", "comment", "severity"), status=201)
        defect_ids[row["id"]] = current["defects"][-1]["id"]
    for row in expected["accidents"]:
        car.change("POST", "/accidents", fields(row, "date_or_period", "description", "severity"), status=201)
    for name in ("accident", "technical"):
        if expected[f"{name}_status"] == "clear":
            car.change("PUT", f"/{name}-status", {"status": "clear"})
    for name in ("legal", "usage"):
        if expected[name]["status"] != "unchecked":
            car.change("PUT", f"/{name}", expected[name])
    for row in expected["overrides"]:
        car.change("PUT", f"/overrides/{row['field']}", fields(row, "value", "comment"))
    for row in expected["body_parts"]:
        if row["status"] != "unchecked":
            car.change("PUT", f"/body/{row['part_id']}", fields(row, "status", "repair_required", "paint_thickness_um", "comment"))
    for group in ("expenses", "benefits"):
        for row in expected[group]:
            if row["origin"] == "manual":
                car.change("POST", f"/{group}", fields(row, "title", "amount"), status=201)
                continue
            if group == "benefits":
                match = next(item for item in car.detail[group] if item["source_key"] == row["source_key"])
            elif row["origin"] == "technical_defect":
                match = next(item for item in car.detail[group] if item["technical_defect_id"] == defect_ids[row["technical_defect_id"]])
            else:
                match = next(item for item in car.detail[group] if item["body_part_id"] == row["body_part_id"])
            if row["amount"] is not None:
                car.change("PUT", f"/{group}/{match['id']}/amount", {"amount": row["amount"]})
            if not row["included"]:
                car.change("PUT", f"/{group}/{match['id']}/inclusion", {"included": False})
    price = expected["negotiation"]["negotiated_price"]
    if price is not None:
        car.change("PUT", "/negotiation", {"negotiated_price": price})
    assert car.detail["negotiation"] == expected["negotiation"]
    assert car.detail["economy"] == expected["economy"]


def test_six_economic_examples_through_http(client, headers):
    for index, expected in enumerate(EXAMPLES):
        car = Car(client, headers, import_car(client, headers, index))
        original = car.detail["listing"]
        populate_economy(car, expected)
        assert car.detail["listing"] == original
        assert car.detail["body_summary"] == expected["body_summary"]


def test_negative_economic_example_through_http(db_url):
    listing = NEGATIVE["listing"]
    parser = SyntheticParser(listing | {"description_status": "available", "description": "Synthetic <b>text</b>"})
    with TestClient(create_app(db_url, importer=parser)) as client:
        owner = {"Authorization": "Bearer " + client.post("/api/session").json()["token"]}
        reply = client.post("/api/cars/import", headers=command_headers(owner), json={"url": listing["listing_url"]})
        assert reply.status_code == 201, reply.text
        car = Car(client, owner, reply.json())
        assert car.detail["listing"]["description"] == "Synthetic <b>text</b>"
        populate_economy(car, NEGATIVE)
        assert car.detail["economy"]["comparison_total"] == -50_000


def test_wire_validation_vectors(client, headers):
    car = Car(client, headers, import_car(client, headers))
    paths = {"ReportInput": "/report", "BodyPartInput": "/body/hood",
             "LegalCheckInput": "/legal"}
    for case in fixture("validation-vectors"):
        name = case["schema"]
        if name in ("LinkedAmountInput", "BargainInput"):
            continue
        reason = case["expected_reason"]
        if reason is None:
            car.change("PUT", paths[name], case["body"])
        else:
            reply = car.request("PUT", paths[name], case["body"])
            assert reply.status_code == 422, (case, reply.text)
            assert reason in {error["reason"] for error in reply.json()["field_errors"]}, (case, reply.text)
            car.assert_saved()
    painted = next(part for part in car.detail["body_parts"] if part["part_id"] == "hood")
    assert type(painted["paint_thickness_um"]) is float and painted["paint_thickness_um"] == 102.123
    assert painted["status"] == "painted" and painted["repair_required"] is True
    assert car.detail["body_summary"]["painted_count"] == car.detail["body_summary"]["repair_count"] == 1
    assert car.detail["report_url"] == "http://report.example/one"
    note = {"title": None, "text": "<script>synthetic</script>"}
    assert car.change("POST", "/notes", note, status=201)["notes"][0]["text"] == note["text"]

    expense = car.detail["expenses"][0]
    path = f"/expenses/{expense['id']}/amount"
    for case in fixture("validation-vectors"):
        if case["schema"] != "LinkedAmountInput":
            continue
        reason = case["expected_reason"]
        if reason is None:
            saved = car.change("PUT", path, case["body"])
            assert saved["expenses"][0]["amount"] == case["body"]["amount"]
            assert saved["economy"]["unpriced_expense_count"] == (case["body"]["amount"] is None)
        else:
            reply = car.request("PUT", path, case["body"])
            assert reply.status_code == 422 and reply.json()["field_errors"][0]["reason"] == reason
            car.assert_saved()


def test_linked_sources_keep_valuation_then_recreate(client, headers):
    car = Car(client, headers, import_car(client, headers))
    original = {"status": "original", "repair_required": False, "paint_thickness_um": None}
    for part in car.detail["body_parts"]:
        car.change("PUT", f"/body/{part['part_id']}", original)
    for path in ("/accident-status", "/technical-status"):
        car.change("PUT", path, {"status": "clear"})
    for path in ("/legal", "/usage"):
        car.change("PUT", path, {"status": "clear", "categories": []})
    car.change("PUT", "/overrides/sunroof", {"value": "yes"})
    expected = {"sunroof", "accidents_clear", "legal_clear", "usage_clear", "body_clear", "technical_clear"}
    assert len(car.detail["benefits"]) == len(expected)
    assert {row["source_key"] for row in car.detail["benefits"] if row["origin"] == "automatic"} == expected
    assert all(row["amount"] is None and row["included"] for row in car.detail["benefits"])

    benefit = next(row for row in car.detail["benefits"] if row["source_key"] == "body_clear")
    path = f"/benefits/{benefit['id']}"
    car.change("PUT", path + "/amount", {"amount": 100})
    car.change("PUT", path + "/inclusion", {"included": False})
    assert car.detail["economy"]["benefits_total"] == 0
    car.change("PUT", "/body/roof", original | {"comment": "Reviewed"})
    saved = next(row for row in car.detail["benefits"] if row["source_key"] == "body_clear")
    assert saved == benefit | {"amount": 100, "included": False}

    repair = original | {"repair_required": True, "comment": "Repair"}
    car.change("PUT", "/body/roof", repair)
    assert len(car.detail["benefits"]) == 5
    expense = car.detail["expenses"][0]
    assert expense["body_part_id"] == "roof" and expense["origin"] == "body_repair"
    car.change("PUT", f"/expenses/{expense['id']}/amount", {"amount": 50})
    assert car.detail["economy"]["expenses_total"] == 50
    car.change("PUT", f"/expenses/{expense['id']}/inclusion", {"included": False})
    assert car.detail["economy"]["expenses_total"] == car.detail["economy"]["included_expense_count"] == 0
    car.change("PUT", f"/expenses/{expense['id']}/amount", {"amount": 0})
    car.change("PUT", "/body/roof", repair | {"comment": "Updated"})
    assert car.detail["expenses"] == [expense | {"source_comment": "Updated", "amount": 0, "included": False}]
    plan = car.request("PUT", "/body/roof", original)
    assert plan.status_code == 409 and plan.json()["code"] == "confirmation_required"
    car.change("PUT", "/body/roof", original, token=plan.json()["confirmation"]["confirmation_token"])
    assert car.detail["expenses"] == []
    restored = next(row for row in car.detail["benefits"] if row["source_key"] == "body_clear")
    assert restored["id"] != benefit["id"] and restored["amount"] is None and restored["included"]
    car.change("PUT", "/body/roof", repair)
    new_expense = car.detail["expenses"][0]
    assert new_expense["id"] != expense["id"] and new_expense["amount"] is None and new_expense["included"]
    car.change("PUT", "/body/roof", {"status": "unchecked", "repair_required": False, "paint_thickness_um": None})
    assert not car.detail["expenses"]
    assert next(row for row in car.detail["body_parts"] if row["part_id"] == "roof") == {
        "part_id": "roof", "status": "unchecked", "work_kind": None, "repair_required": False,
        "paint_thickness_um": None, "comment": None,
    }


@pytest.mark.parametrize("section,category", [("legal", "pledge"), ("usage", "taxi")])
def test_reset_structured_check_requires_confirmation(client, headers, section, category):
    car = Car(client, headers, import_car(client, headers))
    path = "/" + section
    car.change("PUT", path, {"status": "found", "categories": [category], "comment": "Reviewed"})
    unchecked = {"status": "unchecked", "categories": []}
    plan = car.request("PUT", path, unchecked)
    assert plan.status_code == 409 and plan.json()["code"] == "confirmation_required"
    confirmation = plan.json()["confirmation"]
    assert any(item["kind"] == section + "_category" and item["key"] == category for item in confirmation["items"])
    car.assert_saved()
    car.change("PUT", path, unchecked, token=confirmation["confirmation_token"])
    assert car.detail[section] == unchecked | {"comment": None}


def test_found_status_follows_child_state(client, headers):
    car = Car(client, headers, import_car(client, headers))
    for group, status_key, path, body in (
        ("accidents", "accident_status", "/accident-status", {"date_or_period": None, "description": None, "severity": "minor"}),
        ("defects", "technical_status", "/technical-status", {"title": "Synthetic", "severity": "minor", "comment": "Initial"}),
    ):
        assert car.request("PUT", path, {"status": "found"}).status_code == 422
        car.change("POST", f"/{group}", body, status=201)
        assert car.detail[status_key] == "found"
        item_id = car.detail[group][0]["id"]
        if group == "defects":
            old_expense = car.detail["expenses"][0]
            car.change("PUT", f"/{group}/{item_id}", body | {"title": "Updated", "comment": "New"})
            assert car.detail["expenses"] == [old_expense | {"title": "Updated", "source_comment": "New"}]
        car.change("DELETE", f"/{group}/{item_id}")
        assert car.detail[status_key] == "unchecked" and not car.detail[group] and not car.detail["expenses"]
