"""Smoke of the running Uvicorn demo process. Run inside the local Compose Backend."""

import json
from os import environ
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

http = build_opener(ProxyHandler({}))


def request(method, path, headers=None, body=None):
    req = Request(
        environ.get("DROM_SMOKE_API", "http://127.0.0.1:8000") + path, method=method,
        headers={"Content-Type": "application/json", **(headers or {})},
        data=None if body is None else json.dumps(body).encode(),
    )
    try:
        response = http.open(req, timeout=5)
    except HTTPError as error:
        response = error
    with response:
        payload = response.read()
        if path.startswith("/api/"):
            assert response.headers["Cache-Control"] == "no-store"
        return response.status, json.loads(payload) if payload else None


def main():
    status, contract = request("GET", "/openapi.json")
    assert status == 200 and contract["info"]["version"] == "3.0.0"
    assert sum(map(len, contract["paths"].values())) == 36
    status, session = request("POST", "/api/session")
    assert status == 201 and session["token_type"] == "bearer"
    owner = {"Authorization": f"Bearer {session['token']}"}
    assert request("GET", "/api/cars", owner) == (200, [])
    import_headers = owner | {"Idempotency-Key": str(uuid4())}
    listing = {"url": "https://auto.drom.ru/demo/990000001.html"}
    status, car = request("POST", "/api/cars/import", import_headers, listing)
    assert status == 201 and len(car["body_parts"]) == 13 and car["revision"] == 1
    assert request("POST", "/api/cars/import", import_headers, listing) == (201, car)
    path = "/api/cars/" + car["id"]
    headers = owner | {"Idempotency-Key": str(uuid4()), "X-Car-Revision": str(car["revision"])}
    status, updated = request("PUT", path + "/negotiation", headers, {"negotiated_price": car["listing"]["price"] - 1000})
    assert status == 200 and updated["revision"] == 2 and updated["negotiation"]["seller_discount"] == 1000
    assert request("GET", path, owner) == (200, updated)
    headers = headers | {"Idempotency-Key": str(uuid4()), "X-Car-Revision": str(updated["revision"])}
    status, conflict = request("DELETE", path, headers)
    assert status == 409 and conflict["code"] == "confirmation_required"
    headers |= {"Idempotency-Key": str(uuid4()), "X-Confirmation-Token": conflict["confirmation"]["confirmation_token"]}
    assert request("DELETE", path, headers) == request("DELETE", path, headers) == (204, None)
    assert request("GET", "/api/cars", owner) == (200, [])
    print("Demo smoke passed: session, import, replay, revision, confirmation and deletion")


if __name__ == "__main__":
    main()
