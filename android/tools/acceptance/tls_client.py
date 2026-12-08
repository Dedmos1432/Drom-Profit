"""Strict TLS client for the private R2 stand. Never prints or saves the anonymous token."""
import http.client
import json
import os
from pathlib import Path
import socket
import ssl
from uuid import uuid4

PRIVATE = Path(os.environ["LOCALAPPDATA"]) / "DromProfit/android-r2-575d4f2"


class LocalConnection(http.client.HTTPSConnection):
    def __init__(self):
        super().__init__("drom-profit.ru", 20449, timeout=15,
                         context=ssl.create_default_context(cafile=str(PRIVATE / "ca.pem")))

    def connect(self):
        sock = socket.create_connection(("127.0.0.1", self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def request(method, path, body=None, *, token=None, key=None, revision=None, confirmation=None):
    headers = {"Accept": "application/json"}
    if token is not None:
        headers["Authorization"] = "Bearer " + token
    if key is not None:
        headers["Idempotency-Key"] = key
    if revision is not None:
        headers["X-Car-Revision"] = str(revision)
    if confirmation is not None:
        headers["X-Confirmation-Token"] = confirmation
    payload = None
    if body is not None:
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    connection = LocalConnection()
    try:
        connection.request(method, path, payload, headers)
        response = connection.getresponse()
        data = response.read()
        content = json.loads(data) if data and response.headers.get_content_type() == "application/json" else data
        return response.status, dict(response.headers.items()), content
    finally:
        connection.close()


def new_session():
    status, _, data = request("POST", "/api/session")
    assert status == 201 and data["token_type"] == "bearer"
    return data["token"]


if __name__ == "__main__":
    token = new_session()
    status, _, car = request(
        "POST", "/api/cars/import", {"url": "https://auto.drom.ru/demo/990000001.html"},
        token=token, key=str(uuid4()),
    )
    assert status == 201, (status, car)
    destination = Path(__file__).parents[2] / "app/src/test/resources/r2/car-detail.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(car, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Verified strict TLS and captured one synthetic R1 CarDetail fixture")
