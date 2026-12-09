"""Exercise the same confirmation plan vectors as the Web MSW HTTP tests."""
import json
from pathlib import Path

import pytest

from core_http_helpers import command, import_car
from test_core_demo_domain_http import Car


FIXTURES = Path(__file__).resolve().parents[2] / "shared/fixtures"
VECTORS = json.loads((FIXTURES / "confirmation-plan-vectors.json").read_text(encoding="utf-8"))
OVERRIDES = {vector["id"]: vector for vector in json.loads(
    (FIXTURES / "refinement-vectors.json").read_text(encoding="utf-8")
)["confirmationOverrides"]}
VECTORS = [vector | OVERRIDES.get(vector["id"], {}) for vector in VECTORS]


def resolve(value, ids):
    for alias, captured in ids.items():
        value = value.replace("{" + alias + "}", captured)
    return value


@pytest.mark.parametrize("vector", VECTORS, ids=lambda vector: vector["id"])
def test_shared_confirmation_plan(client, headers, vector):
    car = Car(client, headers, import_car(client, headers))
    ids = {}
    for step in vector["setup"]:
        saved = car.change(
            step["method"], resolve(step["path"], ids), step.get("body"),
            status=201 if step["method"] == "POST" else 200,
        )
        for name, pointer in step.get("capture", {}).items():
            item = saved
            for key in pointer.split("/"):
                item = item[int(key)] if isinstance(item, list) else item[key]
            ids[name] = item

    step = vector["command"]
    before = car.detail
    expected_items = [item | {"key": resolve(item["key"], ids)} for item in vector["losses"]]
    if expected_items:
        response = car.request(step["method"], step["path"], step.get("body"))
        assert response.status_code == 409, response.text
        assert response.json()["code"] == "confirmation_required"
        plan = response.json()["confirmation"]
        assert plan["revision"] == before["revision"]
        assert plan["items"] == expected_items
        assert plan["before_total"] == before["economy"]["comparison_total"]
        car.assert_saved()
        saved = car.change(step["method"], step["path"], step.get("body"), token=plan["confirmation_token"])
        assert plan["after_total"] == saved["economy"]["comparison_total"]
    else:
        saved = car.change(step["method"], step["path"], step.get("body"),
                           status=201 if step["method"] == "POST" else 200)

    assert {field: saved[field] for field in vector["final"]} == vector["final"]
    expected_removed = {resolve(alias, ids) for alias in vector.get("plainRemovals", [])}
    expected_removed.update(item["key"] for item in expected_items)
    removed = set()
    for group in ("accidents", "defects", "expenses", "benefits", "notes"):
        existing = {item["id"]: item for item in saved[group]}
        for prior in before[group]:
            if prior["id"] in existing:
                assert prior == existing[prior["id"]]
            else:
                removed.add(prior["id"])
    record_ids = {row["id"] for group in ("accidents", "defects", "expenses", "benefits", "notes")
                  for row in before[group]}
    assert removed == expected_removed & record_ids
    assert saved["economy"]["comparison_total"] - before["economy"]["comparison_total"] == vector.get("totalDelta", 0)


def test_revised_card_rejects_prior_confirmation(client, headers):
    car = Car(client, headers, import_car(client, headers))
    car.change("PUT", "/legal", {"status": "found", "categories": ["pledge"]})
    old = car.detail
    target = {"status": "clear", "categories": []}
    first = car.request("PUT", "/legal", target)
    assert first.status_code == 409
    token = first.json()["confirmation"]["confirmation_token"]
    car.change("POST", "/notes", {"title": "Синтетика", "text": "Синтетическая запись"}, status=201)
    old_revision = command(client, headers, old, "PUT", "/legal", target, token=token)
    assert old_revision.status_code == 409
    assert old_revision.json()["code"] == "revision_conflict"
    assert old_revision.json()["current_revision"] == car.detail["revision"]
    car.assert_saved()

    stale = car.request("PUT", "/legal", target, token=token)
    assert stale.status_code == 409
    assert stale.json()["code"] == "confirmation_required"
    renewed = stale.json()["confirmation"]
    assert renewed["revision"] == car.detail["revision"]
    assert renewed["confirmation_token"] != token
    car.assert_saved()
    note = car.detail["notes"][0]
    car.change("PUT", "/legal", target, token=renewed["confirmation_token"])
    assert car.detail["notes"] == [note]
