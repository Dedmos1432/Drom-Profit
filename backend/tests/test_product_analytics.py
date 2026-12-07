from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import select, text

from app.analytics_schema_v1 import table
from core_http_helpers import SNAPSHOTS, command, command_headers


PATH = "/api/analytics/events"


@pytest.fixture
def analytics_enabled(monkeypatch):
    monkeypatch.setenv("DROM_ANALYTICS_ENABLED", "yes")


def rows(sql_engine):
    with sql_engine.connect() as connection:
        return connection.execute(select(table).order_by(table.c.registered_at)).mappings().all()


def event(kind="app_opened", **props):
    return {"id": str(uuid4()), "occurred_at": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "event": kind, **props}


def batch(*events):
    return {"platform": "web", "version": 1, "events": list(events)}


def test_batch_privacy_deduplication_labels_and_isolation(analytics_enabled, client, headers, new_session, sql_engine):
    opening = event(study="pilot01", participant="R01")
    feature = event("feature_opened", feature="legal")
    other = new_session()
    for _ in range(2):
        response = client.post(PATH, headers=headers, json=batch(opening, feature))
        assert response.status_code == 204 and response.headers["X-Product-Analytics"] == "on"
    assert client.post(PATH, headers=other, json=batch(opening | {"participant": "R02"}, feature)).status_code == 204
    assert client.post(PATH, headers=headers, json=batch(event(study="pilot99", participant="R03"))).status_code == 204
    saved = rows(sql_engine)
    assert len(saved) == 6
    assert {row["participant"] for row in saved if row["event"] == "app_opened"} == {"R01", "R02"}
    assert len({row["pseudonym"] for row in saved}) == 2
    assert all(row["event_id"] not in (opening["id"], feature["id"]) for row in saved)
    with sql_engine.connect() as connection:
        identity, token_hash = connection.execute(text("SELECT id, token_hash FROM sessions LIMIT 1")).one()
        assert identity not in str(saved) and token_hash not in str(saved)
    assert headers["Authorization"].split()[-1] not in str(saved)


@pytest.mark.parametrize("events", [
    lambda: [event("import_succeeded")],
    lambda: [event("feature_saved", feature="expenses")],
    lambda: [event("feature_opened", feature="vin")],
    lambda: [event("feature_opened")],
    lambda: [event(link="https://example.test/synthetic")],
    lambda: [event(study="customer-name", participant="R01")],
    lambda: [event(participant="R01")],
    lambda: [event(id="bad")],
    lambda: [event(occurred_at=(datetime.now(timezone.utc) - timedelta(days=1)).isoformat())],
    lambda: [],
    lambda: [event() for _ in range(21)],
])
def test_bad_event_batch(analytics_enabled, client, headers, sql_engine, events):
    assert client.post(PATH, headers=headers, json=batch(*events())).status_code == 422
    assert [row["event"] for row in rows(sql_engine)] == ["session_created"]


def test_endpoint_access_and_body_limit(analytics_enabled, client, headers):
    assert client.post(PATH, json=batch(event())).status_code == 401
    assert client.post(PATH, headers=headers, content=" " * 8193).status_code == 413
    assert client.post(PATH, headers=headers, json=batch(event()) | {"platform": "other"}).status_code == 422
    assert client.post(PATH, headers=headers, json=batch(event()) | {"version": True}).status_code == 422
    stale = (datetime.now(timezone.utc) - timedelta(minutes=16)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    assert client.post(PATH, headers=headers, json=batch(event(occurred_at=stale))).status_code == 422


def test_authoritative_business_events(analytics_enabled, client, headers, sql_engine):
    headers = headers | {"X-Client-Platform": "web"}
    failed = command_headers(headers)
    for _ in range(2):
        assert client.post("/api/cars/import", headers=failed, json={"url": "not-a-link"}).status_code == 400
    first = command_headers(headers)
    first_body = {"url": SNAPSHOTS[0]["listing_url"]}
    response = client.post("/api/cars/import", headers=first, json=first_body)
    assert response.status_code == 201
    car = response.json()
    assert client.post("/api/cars/import", headers=first, json=first_body).json() == car
    # The same operation ID sent by Web matches the server's import_submitted.
    assert client.post(PATH, headers=headers, json=batch(event("import_submitted", id=first["Idempotency-Key"]))).status_code == 204
    second = client.post("/api/cars/import", headers=command_headers(headers), json={"url": SNAPSHOTS[1]["listing_url"]})
    assert second.status_code == 201

    found = command(client, headers, car, "PUT", "/technical-status", {"status": "found"})
    assert found.status_code == 422
    defect = {"title": "Синтетический недостаток", "severity": "minor"}
    key = str(uuid4())
    created = command(client, headers, car, "POST", "/defects", defect, key=key)
    assert created.status_code == 201
    updated = created.json()
    assert command(client, headers, car, "POST", "/defects", defect, key=key).json() == updated
    assert command(client, headers, car, "PUT", "/technical-status", {"status": "clear"}).json()["code"] == "revision_conflict"
    plan = command(client, headers, updated, "PUT", "/technical-status", {"status": "clear"})
    assert plan.json()["code"] == "confirmation_required"
    assert [row["feature"] for row in rows(sql_engine) if row["event"] == "feature_saved"] == ["technical"]
    token = plan.json()["confirmation"]["confirmation_token"]
    saved = command(client, headers, updated, "PUT", "/technical-status", {"status": "clear"}, token=token).json()
    assert command(client, headers, saved, "PUT", "/technical-status", {"status": "clear"}).status_code == 200
    events = rows(sql_engine)
    assert [row["feature"] for row in events if row["event"] == "feature_saved"] == ["technical", "technical"]
    assert sum(row["event"] == "import_submitted" for row in events) == 3
    assert [row["car_count_class"] for row in events if row["event"] == "import_succeeded"] == [1, 2]
    assert [row["error"] for row in events if row["event"] == "import_failed"] == ["invalid_url"]


def test_authenticated_malformed_imports_are_scoped_and_counted(analytics_enabled, client, headers, sql_engine):
    key = command_headers(headers)
    assert client.post("/api/cars/import", headers=key, content="{").status_code == 400
    assert client.post("/api/cars/import", headers=key, json={}).status_code == 422
    assert client.post("/api/cars/import", headers=command_headers({}), json={}).status_code == 401
    events = rows(sql_engine)
    assert [row["event"] for row in events] == ["session_created", "import_submitted", "import_failed"]
    assert events[-1]["error"] == "invalid_request"


def test_storage_failure_leaves_business_committed(analytics_enabled, client, headers, sql_engine):
    with sql_engine.begin() as connection:
        connection.execute(text("ALTER TABLE product_analytics_events RENAME TO r4_unavailable"))
    result = client.post("/api/cars/import", headers=command_headers(headers), json={"url": SNAPSHOTS[0]["listing_url"]})
    assert result.status_code == 201
    assert client.get("/api/cars", headers=headers).json() == [result.json()]
    assert client.post(PATH, headers=headers, json=batch(event())).status_code == 500


def test_disabled_accepts_without_storage(client, headers, sql_engine):
    response = client.post(PATH, headers=headers, json=batch(event()))
    assert response.status_code == 204 and response.headers["X-Product-Analytics"] == "off"
    assert client.get("/api/cars", headers=headers).headers["X-Product-Analytics"] == "off"
    assert rows(sql_engine) == []
