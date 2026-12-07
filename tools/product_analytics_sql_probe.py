"""Run explicitly in the isolated Backend pytest profile."""
import json
from time import perf_counter_ns
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import event

from app.analytics import utcnow
from app.main import create_app
from core_http_helpers import SNAPSHOTS, command_headers


def test_analytics_sql_and_warm_checkout(db_url, monkeypatch):
    reports = {}
    for mode in ("no", "yes"):
        monkeypatch.setenv("DROM_ANALYTICS_ENABLED", mode)
        with TestClient(create_app(db_url)) as client:
            engine = client.app.state.engine
            statements, checkout = [], []
            original = engine.pool._do_get

            def timed_checkout():
                started = perf_counter_ns()
                try:
                    return original()
                finally:
                    checkout.append((perf_counter_ns() - started) / 1e6)

            monkeypatch.setattr(engine.pool, "_do_get", timed_checkout)

            @event.listens_for(engine, "before_cursor_execute")
            def count_sql(_conn, _cursor, statement, _params, _context, _many):
                statements.append(statement.startswith("SET LOCAL statement_timeout") or
                                  "product_analytics_events" in statement)

            stats = {}
            def measured(name, request, status):
                initial = len(statements)
                response = request()
                assert response.status_code == status
                stats[name] = dict(statements=len(statements) - initial,
                                   analytics_sql=sum(statements[initial:]))
                return response

            token = measured("create", lambda: client.post("/api/session"), 201).json()["token"]
            headers = {"Authorization": "Bearer " + token, "X-Client-Platform": "web"}
            measured("import", lambda: client.post("/api/cars/import", headers=command_headers(headers),
                     json={"url": SNAPSHOTS[0]["listing_url"]}), 201)
            measured("batch", lambda: client.post("/api/analytics/events", headers=headers, json={
                "version": 1, "platform": "web", "events": [{
                    "id": str(uuid4()), "event": "app_opened",
                    "occurred_at": utcnow().isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                }],
            }), 204)
            assert all(item["analytics_sql"] == (2 if mode == "yes" else 0) for item in stats.values())
            reports[mode] = dict(calls=stats, checkouts=len(checkout),
                                 warm_checkout_max_ms=round(max(checkout), 4))
    print("R4_SQL_PROBE " + json.dumps(reports, sort_keys=True))
