"""Run the final refinement scenario on a running, synthetic demo API."""
from uuid import uuid4

from smoke_demo import request


def run():
    assert request("GET", "/openapi.json")[1]["info"]["version"] == "3.0.0"
    status, session = request("POST", "/api/session")
    assert status == 201
    owner = {"Authorization": f"Bearer {session['token']}"}
    listing = {"url": "https://auto.drom.ru/demo/990000001.html"}
    status, car = request("POST", "/api/cars/import", owner | {"Idempotency-Key": str(uuid4())}, listing)
    assert status == 201 and len(car["body_parts"]) == 13
    assert all(p["status"] == "unchecked" and p["work_kind"] is None for p in car["body_parts"])
    assert not car["defects"] and not car["expenses"] and not car["benefits"]
    path = "/api/cars/" + car["id"]
    print("POST session/import → 201/201, revision 1, 13 unchecked parts")

    def change(method, suffix, body=None, *, status=200, token=None, key=None):
        nonlocal car
        headers = owner | {"Idempotency-Key": key or str(uuid4()), "X-Car-Revision": str(car["revision"])}
        if token:
            headers["X-Confirmation-Token"] = token
        response = request(method, path + suffix, headers, body)
        assert response[0] == status, (method, suffix, response[0])
        if status < 300:
            car = response[1]
        return response[1], headers

    part = {"status": "painted", "paint_thickness_um": None}
    change("PUT", "/body/hood", part | {"work_kind": None})
    change("PUT", "/body/hood", part | {"work_kind": "repair", "estimated_work_amount": 30000})
    initial, = car["expenses"]
    assert initial["amount"] == 30000
    change("PUT", "/body/hood", part | {"work_kind": "replace"})
    replacement, = car["expenses"]
    assert (replacement["id"], replacement["amount"]) == (initial["id"], 30000)
    assert replacement["title"] != initial["title"]
    assert car["body_summary"]["replacement_required_count"] == 1
    print("PUT body painted + repair → replace: 200, preserved expense UUID and 30000 ₽")

    expense = f"/expenses/{initial['id']}"
    change("PUT", expense + "/amount", {"amount": 42000})
    change("PUT", expense + "/inclusion", {"included": False})
    assert car["expenses"][0]["amount"] == 42000 and car["economy"]["expenses_total"] == 0
    removal = part | {"work_kind": None, "estimated_work_amount": None}
    error, _ = change("PUT", "/body/hood", removal, status=409)
    assert error["code"] == "confirmation_required"
    plan = error["confirmation"]
    loss, = plan["items"]
    assert (loss["key"], loss["amount"], loss["included"]) == (initial["id"], 42000, False)
    assert plan["before_total"] == plan["after_total"] == car["economy"]["comparison_total"]
    assert request("GET", path, owner) == (200, car)
    saved, confirmed = change("PUT", "/body/hood", removal, token=plan["confirmation_token"])
    assert not saved["expenses"]
    assert request("PUT", path + "/body/hood", confirmed, removal) == (200, saved)
    print("PUT expense amount/inclusion → 200/200; remove body work → 409, then 200 and same 200 replay")

    defect = {"title": "Синтетический недостаток", "severity": "minor"}
    change("POST", "/defects", defect | {"requires_remediation": False}, status=201)
    assert car["technical_status"] == "found" and not car["expenses"]
    change("POST", "/defects", defect | {"requires_remediation": True}, status=201)
    expense_row, = car["expenses"]
    item_id = expense_row["technical_defect_id"]
    assert expense_row["amount"] is None and car["economy"]["is_provisional"]
    change("PUT", "/defects/" + item_id, defect | {"requires_remediation": True, "estimated_work_amount": 0})
    assert car["expenses"][0]["amount"] == 0 and not car["economy"]["is_provisional"]
    print("POST defects false/true → 201/201; PUT estimate 0 → 200, one expense, no unpriced expense")

    record = {"date_or_period": "Демо", "description": None, "severity": "minor"}
    before = car["revision"]
    change("POST", "/accidents", record, status=201)
    assert car["accident_status"] == "found" and car["revision"] == before + 1
    pending, _ = change("PUT", "/accident-status", {"status": "clear"}, status=409)
    assert pending["code"] == "confirmation_required"
    assert request("GET", path, owner) == (200, car)
    change("DELETE", "/accidents/" + car["accidents"][0]["id"])
    assert car["accident_status"] == "unchecked" and not car["accidents"]
    assert request("GET", "/api/cars", owner) == (200, [car])
    print("POST first accident → 201 found; change status → 409; DELETE last record → 200 unchecked")
    return owner, path, car


if __name__ == "__main__":
    run()
