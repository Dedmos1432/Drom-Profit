"""Run all public 2.0 operations through the same HTTP interface as Web."""

from datetime import datetime, timezone
from uuid import uuid4

from contract_http_helpers import ContractHTTP, OPERATIONS
from core_http_helpers import SNAPSHOTS, command, command_headers, import_car


def test_complete_car_lifecycle(client):
    client = ContractHTTP(client)
    session = client.post("/api/session")
    assert session.status_code == 201
    headers = {"Authorization": f"Bearer {session.json()['token']}"}
    assert client.get("/api/cars", headers=headers).json() == []
    analytics = client.post("/api/analytics/events", headers=headers, json={
        "version": 1, "platform": "web", "events": [{
            "id": str(uuid4()), "event": "app_opened",
            "occurred_at": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        }],
    })
    assert analytics.status_code == 204 and analytics.content == b""
    imported = import_car(client, headers)
    car = imported
    assert car["listing"] == SNAPSHOTS[0]
    assert client.get("/api/cars", headers=headers).json() == [car]

    def change(method, suffix, body=None, status=200):
        nonlocal car
        reply = command(client, headers, car, method, suffix, body)
        assert reply.status_code == status, reply.text
        assert reply.headers["Cache-Control"] == "no-store"
        old = car
        car = reply.json()
        assert car["revision"] == old["revision"] + 1 and car["listing"] == imported["listing"]
        assert client.get("/api/cars/" + car["id"], headers=headers).json() == car

    change("PUT", "/report", {"url": "http://report.example/one"})
    assert not car["has_user_records"]
    change("DELETE", "/report")
    change("PUT", "/overrides/year", {"value": 2011})
    assert car["effective_characteristics"]["year"] == 2011
    change("DELETE", "/overrides/year")
    change("PUT", "/legal", {"status": "found", "categories": ["pledge"]})
    change("PUT", "/usage", {"status": "found", "categories": ["taxi"]})
    change("PUT", "/negotiation", {"negotiated_price": imported["listing"]["price"] - 1100})
    change("DELETE", "/negotiation")
    change("PUT", "/body/hood", {"status": "painted", "paint_thickness_um": 0.125, "repair_required": True})

    cost = "/expenses/" + car["expenses"][0]["id"]
    change("PUT", cost + "/amount", {"amount": 10})
    change("PUT", cost + "/inclusion", {"included": False})
    change("PUT", "/accident-status", {"status": "clear"})
    benefit = "/benefits/" + car["benefits"][0]["id"]
    change("PUT", benefit + "/amount", {"amount": 300})
    change("PUT", benefit + "/inclusion", {"included": False})
    change("PUT", "/technical-status", {"status": "clear"})
    for group, body, modified in (
        ("accidents", {"date_or_period": None, "description": None, "severity": "unknown"}, {"severity": "minor"}),
        ("defects", {"title": "Двигатель", "severity": "critical"}, {"comment": "Осмотр"}),
        ("notes", {"title": None, "text": "<b>Сохранить текст</b>"}, {"text": "Исправлено"}),
        ("expenses", {"title": "Диагностика", "amount": None}, {"amount": 0}),
        ("benefits", {"title": "Резина", "amount": 100}, {"title": "Комплект шин"}),
    ):
        change("POST", "/" + group, body, 201)
        item_id = car[group][-1]["id"]
        target = "/" + group + "/" + item_id
        change("PUT", target, body | modified)
        change("DELETE", target)
        assert item_id not in {row["id"] for row in car[group]}

    plan = command(client, headers, car, "DELETE")
    assert plan.status_code == 409 and plan.json()["code"] == "confirmation_required"
    confirmation = plan.json()["confirmation"]
    assert confirmation["after_total"] is None and confirmation["revision"] == car["revision"]
    reply = command(client, headers, car, "DELETE", token=confirmation["confirmation_token"])
    assert reply.status_code == 204 and reply.content == b""
    assert client.get("/api/cars", headers=headers).json() == []
    assert client.operations == set(OPERATIONS)


def test_replay_precedes_revision_and_tombstones(client, headers):
    client = ContractHTTP(client)
    import_key = str(uuid4())
    car = import_car(client, headers, key=import_key)
    key = str(uuid4())
    note = {"title": None, "text": "Новая запись"}
    def retry_note():
        return command(client, headers, car, "POST", "/notes", note, key)
    written = retry_note()
    assert written.status_code == 201 and retry_note().json() == written.json()
    conflict = command(client, headers, car, "POST", "/notes", note | {"text": "Другая запись"}, key)
    assert conflict.status_code == 409 and conflict.json()["code"] == "idempotency_conflict"
    stale = command(client, headers, car, "POST", "/notes", note)
    latest = written.json()
    assert stale.status_code == 409 and stale.json()["current_revision"] == latest["revision"]
    token = command(client, headers, latest, "DELETE").json()["confirmation"]["confirmation_token"]
    delete_key = str(uuid4())
    for _ in range(2):
        deleted = command(client, headers, latest, "DELETE", key=delete_key, token=token)
        assert deleted.status_code == 204 and not deleted.content
    assert retry_note().json()["code"] == "replay_invalidated"
    retry_import = client.post("/api/cars/import", headers=command_headers(headers, key=import_key),
                               json={"url": SNAPSHOTS[0]["listing_url"]})
    assert retry_import.status_code == 409 and retry_import.json()["code"] == "replay_invalidated"
