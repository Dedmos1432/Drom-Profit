"""Runtime conformance to the API 2.0.0 contract."""

import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from contract_http_helpers import CONTRACT, CONTRACT_V1, OPERATIONS, ROOT, resolve, schema, validate_response
from core_http_helpers import command, command_headers, import_car
from test_redis_egress import settings


@pytest.fixture(scope="module")
def runtime():
    return create_app().openapi()


def test_runtime_openapi_is_generated_and_published(client, runtime):
    response = client.get("/openapi.json")
    assert response.status_code == 200 and response.json() == runtime
    assert runtime["openapi"].startswith("3.1.")
    assert runtime["info"]["version"] == CONTRACT["info"]["version"]
    assert client.get("/docs").status_code == 200
    assert {path: set(methods) for path, methods in runtime["paths"].items()} == {
        path: set(methods) for path, methods in CONTRACT["paths"].items()
    }
    assert runtime["components"]["securitySchemes"] == CONTRACT["components"]["securitySchemes"]


def content(document, section):
    return {media: schema(document, body["schema"]) for media, body in section.get("content", {}).items()}


@pytest.mark.parametrize("operation", OPERATIONS)
def test_complete_runtime_operation_schema(runtime, operation):
    path, method, expected = OPERATIONS[operation]
    actual = runtime["paths"][path][method]
    assert actual["operationId"] == operation
    assert actual.get("security", []) == expected.get("security", CONTRACT["security"])

    def parameters(doc, spec):
        return {(p["in"], p["name"]): (p.get("required", False), schema(doc, p["schema"]))
                for p in (resolve(doc, item) for item in spec.get("parameters", []))}

    assert parameters(runtime, actual) == parameters(CONTRACT, expected)
    for part in ("requestBody",):
        assert (part in actual) == (part in expected)
        if part in expected:
            assert actual[part].get("required", False) == expected[part].get("required", False)
            assert content(runtime, actual[part]) == content(CONTRACT, expected[part])
    assert actual["responses"].keys() == expected["responses"].keys()

    def headers(doc, spec):
        return {name.lower(): (h.get("required", False), schema(doc, h["schema"]))
                for name, h in ((n, resolve(doc, obj)) for n, obj in spec.get("headers", {}).items())}

    for status, response in expected["responses"].items():
        received = actual["responses"][status]
        assert headers(runtime, received) == headers(CONTRACT, response)
        assert content(runtime, received) == content(CONTRACT, response)


def test_contract_vectors():
    vectors = json.loads((ROOT / "shared/fixtures/http-contract-vectors.json").read_text())
    for case in vectors:
        args = (case["operation"], case["status"], case["headers"], case["body"])
        if case["accepted"]:
            validate_response(*args, contract=CONTRACT_V1)
        else:
            from jsonschema.exceptions import ValidationError

            with pytest.raises((AssertionError, KeyError, ValidationError)):
                validate_response(*args, contract=CONTRACT_V1)


def test_all_protected_operations_require_bearer(client):
    import re

    for name, (path, method, spec) in OPERATIONS.items():
        if spec.get("security", CONTRACT["security"]) == []:
            continue
        path = re.sub(r"\{[^}]+\}", str(uuid4()), path)
        options = {"json": {}} if "requestBody" in spec else {}
        for headers in ({}, {"Authorization": "Bearer synthetic-invalid"}):
            reply = client.request(method, path, headers=headers, **options)
            assert reply.status_code == 401, (name, reply.text)
            validate_response(name, reply.status_code, reply.headers, reply.json())


@pytest.mark.parametrize("header,value", [
    ("Idempotency-Key", None), ("Idempotency-Key", "invalid"),
    ("X-Car-Revision", None), ("X-Car-Revision", "1.0"),
    ("X-Car-Revision", "0"), ("X-Car-Revision", str(2**53)),
    ("X-Car-Revision", "+1"), ("X-Car-Revision", "1e0"),
])
def test_bad_command_headers_do_not_write(client, headers, header, value):
    car = import_car(client, headers)
    path = "/api/cars/" + car["id"]
    request_headers = command_headers(headers, car["revision"])
    if value is None:
        del request_headers[header]
    else:
        request_headers[header] = value
    response = client.put(path + "/negotiation", headers=request_headers, json={"negotiated_price": 1})
    assert response.status_code == 422
    validate_response("putNegotiation", response.status_code, response.headers, response.json())
    assert response.json()["field_errors"][0]["field"] == header
    assert client.get(path, headers=headers).json() == car


def test_bad_json_unknown_fields_and_obsolete_routes(client, headers):
    car = import_car(client, headers)
    path = "/api/cars/" + car["id"]
    malformed = {"Content-Type": "application/json"}
    for owner, status in (({}, 401), (headers, 400)):
        reply = client.post("/api/cars/import", headers=owner | malformed, content="{")
        assert reply.status_code == status
        validate_response("importCar", status, reply.headers, reply.json())
    reply = command(client, headers, car, "PUT", "/negotiation", {"negotiated_price": 1, "session_id": "unexpected"})
    assert reply.status_code == 422
    validate_response("putNegotiation", reply.status_code, reply.headers, reply.json())
    for method, url, status in (("POST", "/api/cars", 405), ("PATCH", path, 405),
                                ("GET", path + "/summary", 404), ("PUT", path + "/bargain", 404), ("POST", "/api/comparison", 404)):
        response = client.request(method, url, headers=headers)
        assert response.status_code == status
        assert response.headers["Cache-Control"] == "no-store"
        assert response.json()["code"] == ("method_not_allowed" if status == 405 else "not_found")
        assert (status != 405 or response.headers["Allow"])
    assert client.get(path, headers=headers).json() == car


@pytest.mark.parametrize("failure,status", [
    ("source_forbidden", 403), ("listing_unavailable", 404), ("missing_price", 422),
    ("source_identity_mismatch", 502), ("source_invalid_response", 502), ("source_unavailable", 503),
])
def test_synthetic_source_failure_wire(db_url, failure, status):
    from app.services.demo_adapter import DemoParser

    class BrokenSource(DemoParser):
        def fetch_normalized(self, target):
            return {"kind": "failure", "code": failure}

    with TestClient(create_app(db_url, importer=BrokenSource())) as client:
        auth = {"Authorization": "Bearer " + client.post("/api/session").json()["token"]}
        reply = client.post("/api/cars/import", headers=command_headers(auth),
                            json={"url": "https://auto.drom.ru/demo/990000001.html"})
        assert (reply.status_code, reply.json()["code"]) == (status, failure)
        validate_response("importCar", status, reply.headers, reply.json())
        assert client.get("/api/cars", headers=auth).json() == []


def test_cors_preflight_and_safe_errors(db_url, monkeypatch, caplog):
    from app.services.demo_adapter import DemoParser

    class CrashingSource(DemoParser):
        def fetch_normalized(self, target):
            raise RuntimeError("synthetic internal details")

    origin = "http://localhost:5173"
    monkeypatch.setenv("DROM_CORS_ORIGINS", origin)
    with TestClient(create_app(db_url, importer=CrashingSource())) as client:
        for method in ("PUT", "DELETE"):
            for allowed in (True, False):
                preflight = client.options("/api/cars/example", headers={
                    "Origin": origin if allowed else "http://localhost:5174",
                    "Access-Control-Request-Method": method,
                    "Access-Control-Request-Headers": "authorization,idempotency-key,x-car-revision,x-confirmation-token,x-client-platform",
                })
                assert preflight.status_code == (200 if allowed else 400)
                assert preflight.headers.get("Access-Control-Allow-Origin") == (origin if allowed else None)
        unauthorized = client.get("/api/cars", headers={"Origin": origin})
        validate_response("listCars", 401, unauthorized.headers, unauthorized.json())
        auth = {"Authorization": "Bearer " + client.post("/api/session").json()["token"]}
        url = {"url": "https://auto.drom.ru/demo/990000001.html"}
        failed = client.post("/api/cars/import", headers=command_headers(auth | {"Origin": origin}), json=url)
        forbidden = client.post("/api/cars/import",
                                headers=command_headers(auth | {"Origin": "http://localhost:5174"}), json=url)
        for reply in (failed, forbidden):
            assert reply.status_code == 500 and "synthetic internal details" not in reply.text
            validate_response("importCar", 500, reply.headers, reply.json())
            assert "origin" in reply.headers["Vary"].lower()
        assert "Access-Control-Allow-Origin" not in forbidden.headers
        assert "Access-Control-Expose-Headers" not in forbidden.headers
        for reply in (unauthorized, failed):
            assert reply.headers["Access-Control-Allow-Origin"] == origin
            assert set(reply.headers["Access-Control-Expose-Headers"].split(", ")) == {
                "Cache-Control", "Retry-After", "WWW-Authenticate", "X-Product-Analytics",
            }
    assert "synthetic internal details" not in caplog.text
    assert sum(record.getMessage() == "request_failed exception_type=RuntimeError"
               for record in caplog.records) == 2


def test_retry_after_is_persisted_and_exposed(db_url, settings, monkeypatch):
    from app.services.demo_adapter import DemoParser
    from app.services.egress import EgressCoordinator, Policy
    from app.services.listing_cache import ListingCache
    from test_redis_egress import seed

    class RateLimitedSource(DemoParser):
        def fetch_normalized(self, target):
            live_target = target | {"provider_mode": "live"}

            def synthetic_send(flight):
                permit = gate.reserve(flight)
                gate.start(permit)
                raise gate.rate_limited(permit, 60)

            return gate.snapshot(live_target, synthetic_send)

    origin = "http://localhost:5173"
    monkeypatch.setenv("DROM_CORS_ORIGINS", origin)
    with settings.connect() as redis:
        gate = EgressCoordinator(ListingCache(redis, settings), Policy(f"test-{uuid4().hex}", uuid4().hex))
        seed(gate)
        with TestClient(create_app(db_url, importer=RateLimitedSource())) as client:
            owner = {"Authorization": "Bearer " + client.post("/api/session").json()["token"], "Origin": origin}
            for _ in range(2):
                response = client.post("/api/cars/import", headers=command_headers(owner),
                                       json={"url": "https://auto.drom.ru/demo/990000001.html"})
                assert response.status_code == 429
                validate_response("importCar", 429, response.headers, response.json())
                assert 1 <= int(response.headers["Retry-After"]) <= 60
                assert "Retry-After" in response.headers["Access-Control-Expose-Headers"]
            assert client.get("/api/cars", headers=owner).json() == []


def test_hostile_json_literals_keep_safe_validation_errors(client, headers):
    car = import_car(client, headers)
    path = "/api/cars/" + car["id"]
    for suffix, operation, content in (
        ("/overrides/engine_volume_l", "putOverride", '{"value":1e999999999}'),
        ("/negotiation", "putNegotiation", r'{"negotiated_price":1,"\ud800":"unexpected"}'),
        ("/negotiation", "putNegotiation", '{"negotiated_price":1.0}'),
        ("/negotiation", "putNegotiation", '{"negotiated_price":1e0}'),
    ):
        reply = client.put(path + suffix, content=content, headers={
            **command_headers(headers, car["revision"]), "Content-Type": "application/json",
        })
        assert reply.status_code == 422, reply.text
        validate_response(operation, 422, reply.headers, reply.json())
    assert client.get(path, headers=headers).json() == car


def test_pending_import_has_public_409_without_partial_write(db_url):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from app.services.demo_adapter import DemoParser

    started, release = Event(), Event()

    class WaitingSource(DemoParser):
        def fetch_normalized(self, target):
            started.set()
            assert release.wait(timeout=5)
            return super().fetch_normalized(target)

    with TestClient(create_app(db_url, importer=WaitingSource())) as client, ThreadPoolExecutor() as pool:
        owner = {"Authorization": "Bearer " + client.post("/api/session").json()["token"]}
        headers = command_headers(owner)
        body = {"url": "https://auto.drom.ru/demo/990000001.html"}
        first = pool.submit(client.post, "/api/cars/import", headers=headers, json=body)
        try:
            assert started.wait(timeout=3)
            response = client.post("/api/cars/import", headers=headers, json=body)
            assert (response.status_code, response.json()["code"]) == (409, "operation_in_progress")
            validate_response("importCar", 409, response.headers, response.json())
            assert client.get("/api/cars", headers=owner).json() == []
        finally:
            release.set()
        result = first.result(timeout=5)
        assert result.status_code == 201
        validate_response("importCar", 201, result.headers, result.json())
