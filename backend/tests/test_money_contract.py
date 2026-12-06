"""Money regressions exercised through v1 commands and immutable snapshots."""

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.money import MONEY_LIMIT
from core_http_helpers import SNAPSHOTS, command, command_headers, import_car
from test_core_demo_domain_http import SyntheticParser

VECTORS = json.loads((Path(__file__).parents[2] / "shared/fixtures/money-contract-tests.json").read_text())
GROUPS = ("expenses", "benefits")


@pytest.mark.parametrize("row", VECTORS["inputs"], ids=lambda row: row["id"])
def test_shared_money_literals(client, headers, row):
    assert VECTORS["limit"] == MONEY_LIMIT
    car = import_car(client, headers)
    for group in GROUPS:
        content = '{"title":"Synthetic"' + (',"amount":' + row["literal"] if row["literal"] is not None else "") + '}'
        path = f"/api/cars/{car['id']}"
        added = client.post(path + "/" + group, content=content, headers={
            **command_headers(headers, car["revision"]), "Content-Type": "application/json",
        })
        expected = row["expect"]["amount"]
        if expected is None:
            current = added.json()
            assert added.status_code == 201
            assert current[group][0]["amount"] == json.loads(row["literal"])
            assert type(current[group][0]["amount"]) in (int, type(None))
            car = current
        else:
            assert added.status_code == 422 and added.json()["code"] == expected
        assert client.get(path, headers=headers).json() == car


@pytest.mark.parametrize("group", GROUPS)
def test_group_cap_and_atomic_rejection(client, headers, group):
    case = VECTORS["aggregates"]
    car = import_car(client, headers)
    path = "/" + group

    def change(method, url, amount, code):
        nonlocal car
        result = command(client, headers, car, method, url, {"title": "Synthetic", "amount": amount})
        assert result.status_code == code, result.text
        if code < 400:
            car = result.json()
        else:
            assert result.json()["code"] == "amount_out_of_range"
            assert client.get(f"/api/cars/{car['id']}", headers=headers).json() == car

    change("POST", path, case["first"], 201)
    change("POST", path, case["remainder"], 201)
    item = path + "/" + car[group][0]["id"]
    change("POST", path, case["overflow"], 422)
    change("PUT", item, case["first"] + 1, 422)
    for amount in (None, 0, 1):
        change("PUT", item, amount, 200)


def test_derived_boundaries_and_negative_result(db_url):
    case = VECTORS["derivatives"]
    for price, group, amount, expected in (
        (case["max_price"], "expenses", case["max_expenses"], case["adjusted_max"]),
        (case["min_price"], "benefits", case["max_benefits"], case["adjusted_min"]),
    ):
        parser = SyntheticParser(SNAPSHOTS[0] | {"price": price, "market_valuation": 1})
        with TestClient(create_app(db_url, importer=parser)) as client:
            owner = {"Authorization": "Bearer " + client.post("/api/session").json()["token"]}
            car = import_car(client, owner)
            result = command(client, owner, car, "POST", "/" + group,
                             {"title": "Synthetic", "amount": amount})
            assert result.status_code == 201
            detail = result.json()
            assert detail["economy"]["comparison_total"] == expected
            assert detail["listing"]["market_valuation"] == 1
            if group == "expenses":
                assert detail["economy"]["acquisition_cost"] == case["acquisition_cost"]


@pytest.mark.parametrize("group", GROUPS)
@pytest.mark.parametrize("methods", [("POST", "POST"), ("POST", "PUT"), ("PUT", "PUT")])
def test_concurrent_money_updates_preserve_group_cap(client, headers, group, methods):
    car = import_car(client, headers)
    path = "/" + group
    targets = []
    for method in methods:
        if method == "POST":
            targets.append(path)
        else:
            created = command(client, headers, car, "POST", path, {"title": "Synthetic", "amount": 0})
            assert created.status_code == 201
            car = created.json()
            targets.append(path + "/" + car[group][-1]["id"])
    payload = {"title": "Synthetic", "amount": MONEY_LIMIT}
    barrier = Barrier(2, timeout=5)

    def send(method, target):
        barrier.wait()
        return command(client, headers, car, method, target, payload)

    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(send, method, target) for method, target in zip(methods, targets)]
        results = [job.result(timeout=10) for job in jobs]
    assert sum(result.status_code in (200, 201) for result in results) == 1
    index = next(i for i, result in enumerate(results) if result.status_code == 409)
    assert results[index].json()["code"] == "revision_conflict"
    current = results[1 - index].json()
    retried = command(client, headers, current, methods[index], targets[index], payload)
    assert retried.status_code == 422 and retried.json()["code"] == "amount_out_of_range"
    assert sum(row["amount"] for row in current[group]) == MONEY_LIMIT
    assert client.get(f"/api/cars/{car['id']}", headers=headers).json() == current
