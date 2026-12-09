"""API 3.0 refinement vectors against the real HTTP and PostgreSQL stack."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import event, select

from app import schema_v2, store
from contract_http_helpers import validate_response
from core_http_helpers import command, command_headers, import_car
from test_core_demo_domain_http import Car

VECTORS = json.loads((Path(__file__).resolve().parents[2] /
                      "shared/fixtures/refinement-vectors.json").read_text())
LINKED = {case["id"]: case for case in VECTORS["linkedExpenses"]}
PART_PATH = "/body/hood"
BODY = {"status": "painted", "paint_thickness_um": None}
DEFECT = {"title": "Синтетический недостаток", "severity": "minor"}


@pytest.mark.parametrize("case", VECTORS["wire"], ids=lambda case: case["schema"])
def test_wire_vectors(client, headers, case):
    car = Car(client, headers, import_car(client, headers))
    method, path, operation, status = (
        ("PUT", PART_PATH, "putBodyPart", 200) if case["schema"] == "BodyPartInput"
        else ("POST", "/defects", "createDefect", 201)
    )
    response = car.request(method, path, case["body"])
    assert response.status_code == (status if case["valid"] else 422), response.text
    validate_response(operation, response.status_code, response.headers, response.json())
    if not case["valid"]:
        car.assert_saved()


@pytest.mark.parametrize("case", VECTORS["body"], ids=lambda case: case["id"])
def test_body_vectors(client, headers, case):
    car = Car(client, headers, import_car(client, headers))
    before = case.get("previous", {})
    if "allThirteenParts" in before:
        for part in car.detail["body_parts"]:
            car.change("PUT", f"/body/{part['part_id']}", before["allThirteenParts"] | {"paint_thickness_um": None})
        assert car.detail["body_summary"]["all_clear"]
    elif before:
        fields = {k: before[k] for k in ("status", "work_kind")}
        car.change("PUT", PART_PATH, BODY | fields)
        if expense := before.get("linkedExpense"):
            target = f"/expenses/{car.detail['expenses'][0]['id']}"
            car.change("PUT", target + "/amount", {"amount": expense["amount"]})
            car.change("PUT", target + "/inclusion", {"included": expense["included"]})
    path = "/body/" + case.get("part_id", "hood")
    expected = case["expected"]
    reply = car.request("PUT", path, case["input"])
    assert reply.status_code == expected["http"], reply.text
    data = reply.json()
    validate_response("putBodyPart", reply.status_code, reply.headers, data)
    if reply.status_code == 422:
        assert data["code"] == expected["code"]
        assert data["field_errors"][0]["field"] == expected["field"]
        assert data["field_errors"][0]["reason"] == "incompatible_state"
        car.assert_saved()
        return
    if reply.status_code == 409:
        car.assert_saved()
        loss, = data["confirmation"]["items"]
        assert expected["loss"].items() <= loss.items()
        data = car.change("PUT", path, case["input"], token=data["confirmation"]["confirmation_token"])
        expected = expected["onConfirm"]
    part = next(p for p in data["body_parts"] if p["part_id"] == path.rsplit("/", 1)[1])
    assert part["repair_required"] == (part["work_kind"] is not None)
    for result in (part, data["body_summary"], {"linkedExpenseCount": len(data["expenses"])}):
        assert all(result[field] == expected[field] for field in result.keys() & expected.keys())
    if source := expected.get("removedBenefit"):
        assert not any(b["source_key"] == source for b in data["benefits"])


@pytest.mark.parametrize("case", VECTORS["defects"], ids=lambda case: case["id"])
def test_defect_vectors(client, headers, case):
    car = Car(client, headers, import_car(client, headers))
    prior = case.get("previous")
    path = "/defects"
    expense_id = None
    if prior:
        body = DEFECT | {"requires_remediation": prior["requires_remediation"]}
        if expense := prior.get("expense"):
            body["estimated_work_amount"] = expense["amount"]
        saved = car.change("POST", path, body, status=201)
        path += "/" + saved["defects"][0]["id"]
        if prior.get("expense"):
            expense_id = saved["expenses"][0]["id"]
            car.change("PUT", f"/expenses/{expense_id}/inclusion", {"included": expense["included"]})
    expected = case["expected"]
    reply = car.request(case["method"], path, case["input"])
    assert reply.status_code == expected["http"], reply.text
    result = reply.json()
    validate_response("createDefect" if case["method"] == "POST" else "updateDefect",
                      reply.status_code, reply.headers, result)
    if reply.status_code == 422:
        assert result["field_errors"][0]["field"] == expected["field"]
        car.assert_saved()
        return
    if reply.status_code == 409:
        plan = result["confirmation"]
        loss, = plan["items"]
        assert expected["loss"].items() <= loss.items() and loss["key"] == expense_id
        assert plan["after_total"] - plan["before_total"] == expected["difference"]
        car.assert_saved()
        key = str(uuid4())
        apply = dict(key=key, token=plan["confirmation_token"])
        request = lambda: command(client, headers, car.detail, "PUT", path, case["input"], **apply)
        confirmed, replay = request(), request()
        expected = expected["onConfirm"]
        assert confirmed.status_code == replay.status_code == expected["http"]
        assert confirmed.json() == replay.json()
        result = confirmed.json()
    defect, = result["defects"]
    assert defect["requires_remediation"] == expected["requires_remediation"]
    assert result["technical_status"] == expected.get("technical_status", "found")
    expenses = result["expenses"]
    if "linkedExpenseCount" in expected:
        assert len(expenses) == expected["linkedExpenseCount"]
    if "amount" in expected:
        assert (expenses[0]["amount"], expenses[0]["included"]) == (expected["amount"], expected["included"])
    if "expense" in expected:
        assert expenses[0].items() >= (expected["expense"] | {"id": expense_id}).items()


def source(car, kind, amount=None):
    if kind == "body":
        body = BODY | {"work_kind": "repair"}
        car.change("PUT", PART_PATH, body | {"estimated_work_amount": amount})
        return PART_PATH, body, {"work_kind": None}
    body = DEFECT | {"requires_remediation": True}
    car.change("POST", "/defects", body | {"estimated_work_amount": amount}, status=201)
    return "/defects/" + car.detail["defects"][0]["id"], body, {"requires_remediation": False}


@pytest.mark.parametrize("kind", ["body", "defect"])
def test_linked_edit_replay_and_group_limit(client, headers, kind):
    car = Car(client, headers, import_car(client, headers))
    case = LINKED["linked.estimate_edit_and_clear"]
    path, body, remove = source(car, kind, case["previous"]["expense"]["amount"])
    expense_id = car.detail["expenses"][0]["id"]
    expense_path = f"/expenses/{expense_id}"
    for edit, amount, unpriced in zip(case["changes"], case["expected"]["amounts"],
                                     case["expected"]["unpricedExpenseCounts"], strict=True):
        saved = car.change("PUT", path, body | edit)
        expense, = saved["expenses"]
        assert (expense["id"], expense["amount"]) == (expense_id, amount)
        assert saved["economy"]["unpriced_expense_count"] == unpriced

    case = LINKED["linked.update_in_expenses_is_visible_in_source"]
    car.change("PUT", expense_path + "/amount", case["command"]["body"])
    assert car.change("PUT", path, body)["expenses"][0]["amount"] == case["expected"]["amountReadBySource"]
    car.change("PUT", expense_path + "/inclusion", {"included": False})
    assert car.detail["economy"]["expenses_total"] == 0
    car.change("PUT", expense_path + "/inclusion", {"included": True})
    assert car.detail["economy"]["expenses_total"] == case["expected"]["amountReadBySource"]

    case = LINKED["linked.retry_after_lost_response"]
    key = str(uuid4())
    first = car.request("PUT", path, body | case["input"], key=key)
    retry = car.request("PUT", path, body | case["input"], key=key)
    assert first.status_code == retry.status_code == 200 and first.json() == retry.json()
    assert first.json()["revision"] == car.detail["revision"] + case["expected"]["revisionDelta"]
    assert len(first.json()["expenses"]) == case["expected"]["linkedExpenseCount"]
    car.detail = first.json()

    case = LINKED["linked.replay_presence_changes_command"]
    key = str(uuid4())
    no_op = car.request("PUT", path, body | case["originalBody"], key=key)
    assert no_op.status_code == 200 and no_op.json() == car.detail
    conflict = car.request("PUT", path, body | case["retryBody"], key=key)
    assert (conflict.status_code, conflict.json()["code"]) == (case["expected"]["http"], case["expected"]["code"])

    case = LINKED["linked.remove_then_create_fresh"]
    car.change("PUT", path, body | {"estimated_work_amount": case["previous"]["expense"]["amount"]})
    removal = car.request("PUT", path, body | remove)
    assert removal.status_code == 409
    car.change("PUT", path, body | remove, token=removal.json()["confirmation"]["confirmation_token"])
    assert car.detail["expenses"] == []
    new, = car.change("PUT", path, body)["expenses"]
    assert new["id"] != expense_id and new["amount"] is None and new["included"]

    case = LINKED["linked.reject_group_cap_even_if_excluded"]
    other_path = "/body/roof"
    car.change("PUT", other_path, BODY | {"work_kind": "repair",
                                          "estimated_work_amount": case["previous"]["otherExpense"]["amount"]})
    other_id = next(e["id"] for e in car.detail["expenses"] if e["body_part_id"] == "roof")
    car.change("PUT", f"/expenses/{other_id}/inclusion", {"included": False})
    cap = car.request("PUT", path, body | case["input"])
    assert (cap.status_code, cap.json()["code"]) == (case["expected"]["http"], case["expected"]["code"])
    assert cap.json()["field_errors"][0]["field"] == "estimated_work_amount"
    car.assert_saved()


def test_linked_body_kind_switch(client, headers):
    car = Car(client, headers, import_car(client, headers))
    case = LINKED["linked.body_switch_kind"]
    path, body, _ = source(car, "body", case["previous"]["expense"]["amount"])
    original, = car.detail["expenses"]
    car.change("PUT", f"/expenses/{original['id']}/inclusion", {"included": False})
    previous_title = original["title"]
    for change in case["changes"]:
        expense, = car.change("PUT", path, body | change)["expenses"]
        expected = case["expected"]["afterEach"]["expense"] | {"id": original["id"]}
        assert expected.items() <= expense.items() and expense["title"] != previous_title
        previous_title = expense["title"]


@pytest.mark.parametrize("phase", ["source", "expense"])
def test_source_and_replay_rollback(client, headers, sql_engine, monkeypatch, phase):
    car = Car(client, headers, import_car(client, headers))
    table = "technical_defects" if phase == "source" else "expenses"
    key = str(uuid4())
    original = store._write_children

    def write_children(db, car_id, original_detail, changed):
        def fail_after_write(connection, cursor, statement, params, context, executemany):
            if statement.startswith("INSERT INTO " + table):
                raise RuntimeError("synthetic transaction failure")

        connection = db.connection()
        event.listen(connection, "after_cursor_execute", fail_after_write)
        try:
            original(db, car_id, original_detail, changed)
        finally:
            event.remove(connection, "after_cursor_execute", fail_after_write)

    monkeypatch.setattr(store, "_write_children", write_children)

    body = DEFECT | {"requires_remediation": True, "estimated_work_amount": 40}
    failed = car.request("POST", "/defects", body, key=key)
    assert (failed.status_code, failed.json()["code"]) == (500, "internal_error")
    car.assert_saved()
    with sql_engine.connect() as conn:
        for table in (schema_v2.defects, schema_v2.expenses):
            assert not conn.scalar(select(table.c.id).where(table.c.car_id == car.detail["id"]))
        assert not conn.scalar(select(schema_v2.replays.c.operation_key).where(schema_v2.replays.c.operation_key == key))
    monkeypatch.undo()
    saved = car.request("POST", "/defects", body, key=key)
    assert saved.status_code == 201 and saved.json()["revision"] == car.detail["revision"] + 1


@pytest.mark.parametrize("remove", [False, True])
def test_concurrent_source_and_expense(client, headers, remove):
    car = Car(client, headers, import_car(client, headers))
    path, body, no_work = source(car, "body", 100)
    item, = car.detail["expenses"]
    proposed = body | (no_work if remove else {"work_kind": "replace", "estimated_work_amount": 200})
    token = None
    if remove:
        pending = car.request("PUT", path, proposed)
        assert pending.status_code == 409
        token = pending.json()["confirmation"]["confirmation_token"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        source_req = pool.submit(car.request, "PUT", path, proposed, token=token)
        expense_req = pool.submit(car.request, "PUT", f"/expenses/{item['id']}/amount", {"amount": 300})
        source_reply, expense_reply = source_req.result(), expense_req.result()
    assert sorted([source_reply.status_code, expense_reply.status_code]) in ([200, 409], [200, 404])
    winner = next(reply.json() for reply in (source_reply, expense_reply) if reply.status_code == 200)
    assert winner["revision"] == car.detail["revision"] + 1
    assert client.get("/api/cars/" + car.detail["id"], headers=headers).json() == winner


@pytest.mark.parametrize("literal", ["0.0", "0e0", "false", '"0"', "-1", "1000000000001"])
@pytest.mark.parametrize("kind", ["body", "defect"])
def test_strict_json_estimate(client, headers, kind, literal):
    car = import_car(client, headers)
    body = BODY | {"work_kind": "replace"} if kind == "body" else DEFECT | {"requires_remediation": True}
    method, suffix = ("PUT", PART_PATH) if kind == "body" else ("POST", "/defects")
    raw = json.dumps(body)[:-1] + ', "estimated_work_amount": ' + literal + '}'
    reply = client.request(method, f"/api/cars/{car['id']}" + suffix, content=raw,
                           headers=command_headers(headers, car["revision"]) | {"Content-Type": "application/json"})
    assert (reply.status_code, reply.json()["code"]) == (422, "validation_error")
    assert reply.json()["field_errors"][0]["field"] == "estimated_work_amount"
    assert client.get(f"/api/cars/{car['id']}", headers=headers).json() == car


STATUS_VECTORS = [case for case in VECTORS["statusTransitions"] if "command" in case]


@pytest.mark.parametrize("case", STATUS_VECTORS, ids=lambda case: case["id"])
def test_status_transition_vectors(client, headers, case):
    car = Car(client, headers, import_car(client, headers))
    group = case["id"].split(".")[1]
    status_key, status_path, record = (
        ("accident_status", "/accident-status", {"date_or_period": None, "description": None, "severity": "minor"})
        if group == "accidents" else ("technical_status", "/technical-status", DEFECT)
    )
    before = case["before"]
    if before[status_key] == "clear":
        car.change("PUT", status_path, {"status": "clear"})
        if benefit := before.get("automaticBenefit"):
            benefit_path = f"/benefits/{car.detail['benefits'][0]['id']}"
            car.change("PUT", benefit_path + "/amount", {"amount": benefit["amount"]})
            car.change("PUT", benefit_path + "/inclusion", {"included": benefit["included"]})
    for _ in range(before["recordCount"]):
        car.change("POST", "/" + group, record, status=201)
    old = car.detail
    step, expected = case["command"], case["expected"]
    body = step["body"]
    if group == "accidents" and step["method"] == "POST":
        # The vector abbreviates AccidentInput. Its nullable description is required on the wire.
        body = {"description": None} | body
    reply = car.request(step["method"], step["path"], body)
    assert reply.status_code == expected["http"], reply.text
    result = reply.json()
    if reply.status_code == 422:
        assert result["code"] == expected["code"]
        car.assert_saved()
        return
    if reply.status_code == 409:
        assert result["code"] == expected["code"]
        plan = result["confirmation"]
        if "lossKinds" in expected:
            assert [item["kind"] for item in plan["items"]] == expected["lossKinds"]
        else:
            assert {item["key"] for item in plan["items"]} >= {item["id"] for item in old[group]}
        car.assert_saved()
        expected = expected["onConfirm"]
        result = car.change(step["method"], step["path"], body, status=expected["http"],
                            token=plan["confirmation_token"])
    assert result[status_key] == expected[status_key]
    if "recordCount" in expected:
        assert len(result[group]) == expected["recordCount"]
    if "revisionDelta" in expected:
        assert result["revision"] == old["revision"] + expected["revisionDelta"]
    if expected.get("automaticBenefitRemoved"):
        assert not result["benefits"]


def test_update_defect_confirmation_is_bound_to_session_car_and_body(client, headers, new_session):
    first = Car(client, headers, import_car(client, headers))
    second = Car(client, headers, import_car(client, headers, index=1))
    other_owner = new_session()
    other = Car(client, other_owner, import_car(client, other_owner))
    first_path, body, remove = source(first, "defect", 30000)
    second_path, _, _ = source(second, "defect", 30000)
    other_path, _, _ = source(other, "defect", 30000)
    removal = body | remove | {"estimated_work_amount": None}
    plan = first.request("PUT", first_path, removal)
    assert plan.status_code == 409
    token = plan.json()["confirmation"]["confirmation_token"]
    for car, path, candidate, supplied in (
        (first, first_path, removal, "invalid"),
        (first, first_path, body | remove, token),
        (second, second_path, removal, token),
        (other, other_path, removal, token),
    ):
        reply = car.request("PUT", path, candidate, token=supplied)
        assert (reply.status_code, reply.json()["code"]) == (409, "confirmation_required")
        car.assert_saved()
    foreign = command(client, other_owner, first.detail, "PUT", first_path, removal, token=token)
    assert (foreign.status_code, foreign.json()["code"]) == (404, "not_found")
    first.change("PUT", first_path, removal, token=token)
    assert first.detail["expenses"] == []


@pytest.mark.parametrize(("group", "field", "path", "operation", "record"), [
    ("accidents", "accident_status", "/accident-status", "putAccidentStatus",
     {"date_or_period": None, "description": None, "severity": "minor"}),
    ("defects", "technical_status", "/technical-status", "putTechnicalStatus", DEFECT),
])
@pytest.mark.parametrize(("previous", "target"), [("unchecked", "clear"), ("clear", "clear"),
                                                ("unchecked", "unchecked")])
def test_status_change_confirms_deleted_records_even_if_status_is_inconsistent(
        client, headers, sql_engine, group, field, path, operation, record, previous, target):
    car = Car(client, headers, import_car(client, headers))
    for _ in range(2):
        car.change("POST", "/" + group, record, status=201)
    with sql_engine.begin() as conn:
        conn.execute(schema_v2.cars.update().where(schema_v2.cars.c.id == car.detail["id"])
                     .values({field: previous}))
        if previous == "clear":
            # Keep the automatic benefit consistent so the only corruption is the extra records.
            source_key = "accidents_clear" if group == "accidents" else "technical_clear"
            conn.execute(schema_v2.benefits.insert().values(
                car_id=car.detail["id"], id=str(uuid4()), title="Synthetic", origin="automatic", source_key=source_key,
            ))
    endpoint = "/api/cars/" + car.detail["id"]
    car.detail = client.get(endpoint, headers=headers).json()
    before = car.detail
    request_body = {"status": target}
    pending = car.request("PUT", path, request_body)
    assert (pending.status_code, pending.json()["code"]) == (409, "confirmation_required")
    validate_response(operation, 409, pending.headers, pending.json())
    plan = pending.json()["confirmation"]
    assert {item["key"] for item in plan["items"] if item["kind"] in {"accident", "defect"}} == {
        record["id"] for record in before[group]
    }
    assert {item["key"] for item in plan["items"] if item["kind"] == "expense"} == {
        expense["id"] for expense in before["expenses"]
    }
    assert plan["revision"] == before["revision"]
    assert plan["before_total"] == before["economy"]["comparison_total"]
    car.assert_saved()
    saved = car.change("PUT", path, request_body, token=plan["confirmation_token"])
    assert saved[field] == target and not saved[group] and not saved["expenses"]
    assert saved["revision"] == before["revision"] + 1
    assert plan["after_total"] == saved["economy"]["comparison_total"]


@pytest.mark.parametrize("table", [schema_v2.expenses, schema_v2.benefits], ids=["expenses", "benefits"])
def test_corrupt_saved_estimates_are_internal_errors(client, headers, sql_engine, table):
    car = import_car(client, headers)
    with sql_engine.begin() as conn:
        conn.execute(table.insert(), [
            dict(id=str(uuid4()), car_id=car["id"], title="Synthetic", amount=10**12, origin="manual"),
            dict(id=str(uuid4()), car_id=car["id"], title="Synthetic", amount=1, origin="manual"),
        ])
    for operation, response in [
        ("listCars", client.get("/api/cars", headers=headers)),
        ("getCar", client.get("/api/cars/" + car["id"], headers=headers)),
        ("putTechnicalStatus", command(client, headers, car, "PUT", "/technical-status", {"status": "clear"})),
    ]:
        assert (response.status_code, response.json()["code"]) == (500, "internal_error")
        validate_response(operation, 500, response.headers, response.json())
    with sql_engine.connect() as conn:
        assert sorted(conn.scalars(select(table.c.amount)).all()) == [1, 10**12]
        assert conn.scalar(select(schema_v2.cars.c.revision)) == car["revision"]
