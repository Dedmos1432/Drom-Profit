"""Synthetic HTTP witnesses executed explicitly outside the default pytest set."""
import pytest

from core_http_helpers import command, import_car
from test_core_demo_domain_http import Car


@pytest.mark.parametrize(("section", "category"), [("legal", "pledge"), ("usage", "taxi")])
def test_category_title_and_comment_loss(client, headers, section, category):
    car = Car(client, headers, import_car(client, headers))
    original = {"status": "found", "categories": [category], "comment": "Синтетический комментарий"}
    target = {"status": "unchecked", "categories": []}
    car.change("PUT", "/" + section, original)
    response = car.request("PUT", "/" + section, target)
    assert response.status_code == 409
    plan = response.json()["confirmation"]
    assert {(item["kind"], item["key"], item["title"]) for item in plan["items"]} == {
        ("inspection", section, "Юридическая проверка" if section == "legal" else "История эксплуатации"),
        (section + "_category", category, category),
    }
    car.assert_saved()
    car.change("PUT", "/" + section, target, token=plan["confirmation_token"])
    assert car.detail[section] == target | {"comment": None}


def test_revised_card_rejects_prior_confirmation(client, headers):
    car = Car(client, headers, import_car(client, headers))
    car.change("PUT", "/legal", {"status": "found", "categories": ["pledge"]})
    target = {"status": "clear", "categories": []}
    old = car.detail
    first = car.request("PUT", "/legal", target)
    assert first.status_code == 409
    token = first.json()["confirmation"]["confirmation_token"]
    car.change("POST", "/notes", {"title": "Синтетика", "text": "Синтетическая запись"}, status=201)
    old_revision = command(client, headers, old, "PUT", "/legal", target, token=token)
    assert old_revision.status_code == 409
    assert old_revision.json()["code"] == "revision_conflict"
    assert old_revision.json()["current_revision"] == car.detail["revision"]
    stale = car.request("PUT", "/legal", target, token=token)
    assert stale.status_code == 409
    assert stale.json()["code"] == "confirmation_required"
    renewed = stale.json()["confirmation"]
    assert renewed["revision"] == car.detail["revision"]
    assert renewed["confirmation_token"] != token
    car.assert_saved()
    car.change("PUT", "/legal", target, token=renewed["confirmation_token"])
    assert len(car.detail["notes"]) == 1


def test_status_reset_preserves_manual_expense(client, headers):
    car = Car(client, headers, import_car(client, headers))
    car.change("POST", "/expenses", {"title": "Синтетический ручной расход", "amount": 100}, status=201)
    manual = car.detail["expenses"][0]
    car.change("POST", "/defects", {"title": "Синтетический недостаток", "severity": "minor"}, status=201)
    linked = next(row for row in car.detail["expenses"] if row["origin"] == "technical_defect")
    car.change("PUT", f"/expenses/{linked['id']}/amount", {"amount": 0})
    reset = {"status": "clear"}
    response = car.request("PUT", "/technical-status", reset)
    assert response.status_code == 409
    plan = response.json()["confirmation"]
    assert {item["key"] for item in plan["items"] if item["kind"] == "expense"} == {linked["id"]}
    car.assert_saved()
    car.change("PUT", "/technical-status", reset, token=plan["confirmation_token"])
    assert car.detail["expenses"] == [manual]


def test_backend_previews_losing_comment_when_replacing_clear_check(client, headers):
    car = Car(client, headers, import_car(client, headers))
    old = {"status": "clear", "categories": [], "comment": "Синтетический комментарий"}
    target = {"status": "found", "categories": ["pledge"], "comment": None}
    car.change("PUT", "/legal", old)
    result = car.request("PUT", "/legal", target)
    assert result.status_code == 409
    assert result.json()["code"] == "confirmation_required"
    items = result.json()["confirmation"]["items"]
    assert {(item["kind"], item["key"]) for item in items if item["kind"] == "inspection"} == {
        ("inspection", "legal"),
    }
    assert any(item["kind"] == "benefit" and item["amount"] is None for item in items)
    car.assert_saved()
