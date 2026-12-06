"""Run the approved price and target-price vectors against Core 2.0."""

import json
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.domain import economy, initial_detail, refresh
from app.main import create_app
from app.wire import Economy, Negotiation
from contract_http_helpers import ROOT, validate_response
from core_http_helpers import SNAPSHOTS, command, command_headers, import_car
from test_core_demo_domain_http import SyntheticParser

VECTORS = json.loads((ROOT / "shared/proposals/negotiation-2.0.0/vectors.json").read_text(encoding="utf-8"))


def assert_economy(actual, negotiation, expected):
    wire_expected = {name: expected[name] for name in actual if name in expected}
    assert {name: actual[name] for name in wire_expected} == wire_expected
    assert negotiation["seller_discount"] == expected["seller_discount"]
    assert Economy.model_validate(actual) and Negotiation.model_validate(negotiation)
    target = actual["target_purchase_price"]
    gap = actual["target_price_gap"]
    assessment = "unavailable" if target <= 0 else "above" if gap > 0 else "below" if gap < 0 else "equal"
    assert assessment == expected["assessment"]
    assert ("listing" if negotiation["negotiated_price"] is None else "seller") == expected["assessment_basis"]


@pytest.mark.parametrize("case", VECTORS["economy"], ids=lambda v: v["name"])
def test_economic_vector(case):
    inputs = case["input"]
    listing = SNAPSHOTS[0] | {"price": inputs["listing_price"], "market_valuation": inputs["market_valuation"]}
    detail = initial_detail(str(uuid4()), listing)
    for name in ("expenses", "benefits"):
        detail[name] = [row | {"origin": "manual"} for row in inputs[name]]
    refresh(detail, inputs["negotiated_price"])
    actual = economy(inputs["listing_price"], inputs["negotiated_price"], inputs["expenses"], inputs["benefits"])
    assert actual == detail["economy"]
    assert detail["negotiation"]["negotiated_price"] == inputs["negotiated_price"]
    assert detail["listing"]["market_valuation"] == inputs["market_valuation"]
    assert_economy(actual, detail["negotiation"], case["expected"])


def test_all_raw_validation_vectors(db_url):
    for price in {case["listing_price"] for case in VECTORS["validation"]}:
        listing = SNAPSHOTS[0] | {"price": price}
        with TestClient(create_app(db_url, importer=SyntheticParser(listing))) as client:
            owner = {"Authorization": "Bearer " + client.post("/api/session").json()["token"]}
            car = import_car(client, owner)
            path = f"/api/cars/{car['id']}"
            for case in (v for v in VECTORS["validation"] if v["listing_price"] == price):
                expected = case["expected"]
                headers = command_headers(owner, car["revision"]) | {"Content-Type": "application/json"}
                reply = client.put(path + "/negotiation", headers=headers, content=case["raw_body"])
                assert reply.status_code == expected["status"], (case["name"], reply.text)
                data = reply.json()
                validate_response("putNegotiation", reply.status_code, reply.headers, data)
                if reply.status_code == 200:
                    car = data
                else:
                    assert data["code"] == expected["code"]
                    if "reason" in expected:
                        field = data["field_errors"][0]
                        assert (field["field"], field["reason"]) == (expected["field"], expected["reason"])
                assert client.get(path, headers=owner).json() == car


@pytest.mark.parametrize("case", [v for v in VECTORS["economy"] if v["name"] in {
    "A", "B", "one_unpriced_expense_and_valid_negotiation"
}], ids=lambda v: v["name"])
def test_saved_economic_scenario_after_restart(db_url, case):
    inputs = case["input"]
    listing = SNAPSHOTS[0] | {"price": inputs["listing_price"], "market_valuation": inputs["market_valuation"]}
    with TestClient(create_app(db_url, importer=SyntheticParser(listing))) as client:
        owner = {"Authorization": "Bearer " + client.post("/api/session").json()["token"]}
        car = import_car(client, owner)
        for group in ("expenses", "benefits"):
            for row in inputs[group]:
                reply = command(client, owner, car, "POST", "/" + group, {"title": "Synthetic", "amount": row["amount"]})
                assert reply.status_code == 201
                car = reply.json()
        body = {"negotiated_price": inputs["negotiated_price"]}
        key = str(uuid4())
        stored = command(client, owner, car, "PUT", "/negotiation", body, key)
        assert stored.status_code == 200
        saved = stored.json()
        assert_economy(saved["economy"], saved["negotiation"], case["expected"])
        assert saved["listing"] == listing
    with TestClient(create_app(db_url, importer=SyntheticParser(listing))) as restarted:
        path = f"/api/cars/{car['id']}"
        assert restarted.get(path, headers=owner).json() == saved
        assert command(restarted, owner, car, "PUT", "/negotiation", body, key).json() == saved
        cleared = command(restarted, owner, saved, "DELETE", "/negotiation")
        assert cleared.status_code == 200
        validate_response("deleteNegotiation", 200, cleared.headers, cleared.json())
        expected_fields = {key: value for key, value in saved.items() if key not in {"negotiation", "economy", "revision"}}
        assert {key: cleared.json()[key] for key in expected_fields} == expected_fields
        assert cleared.json()["economy"]["purchase_price"] == inputs["listing_price"]
        assert cleared.json()["economy"]["is_provisional"] == saved["economy"]["is_provisional"]


def test_equal_listing_is_a_record_and_delete_is_idempotent(client, headers, new_session):
    car = import_car(client, headers)
    path = f"/api/cars/{car['id']}/negotiation"
    body = {"negotiated_price": car["listing"]["price"]}
    saved = command(client, headers, car, "PUT", "/negotiation", body).json()
    assert saved["negotiation"] == body | {"seller_discount": 0}
    assert saved["has_user_records"] and saved["revision"] == car["revision"] + 1
    assert command(client, headers, saved, "PUT", "/negotiation", body).json() == saved
    for method, data in (("PUT", body), ("DELETE", None)):
        assert command(client, new_session(), saved, method, "/negotiation", data).status_code == 404
    for payload in ("{}", "{"):
        bad = client.request("DELETE", path, content=payload,
                             headers=command_headers(headers, saved["revision"]) | {"Content-Type": "application/json"})
        assert (bad.status_code, bad.json()["field_errors"][0]["reason"]) == (422, "invalid_value")
    key = str(uuid4())
    cleared = command(client, headers, saved, "DELETE", "/negotiation", key=key)
    assert cleared.status_code == 200
    assert command(client, headers, saved, "DELETE", "/negotiation", key=key).json() == cleared.json()
    assert command(client, headers, cleared.json(), "DELETE", "/negotiation").json() == cleared.json()
    assert not cleared.json()["has_user_records"]
    assert cleared.json()["revision"] == saved["revision"] + 1
    assert cleared.json()["negotiation"] == {"negotiated_price": None, "seller_discount": None}


def test_concurrent_negotiations_share_revision_and_check_command_key(client, headers):
    car = import_car(client, headers)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(command, client, headers, car, "PUT", "/negotiation", {"negotiated_price": price})
                   for price in (1000, 1001)]
        results = sorted((f.result(timeout=5) for f in futures), key=lambda response: response.status_code)
    winner, loser = results
    assert (winner.status_code, loser.status_code) == (200, 409)
    assert loser.json()["code"] == "revision_conflict"
    assert loser.json()["current_revision"] == winner.json()["revision"]
    key = str(uuid4())
    assert command(client, headers, winner.json(), "DELETE", "/negotiation", key=key).status_code == 200
    assert command(client, headers, winner.json(), "PUT", "/negotiation", {"negotiated_price": 1000}, key).json()[
        "code"] == "idempotency_conflict"
