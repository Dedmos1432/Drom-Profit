"""Verify the Android candidate through its loopback HTTPS proxy."""
import argparse
import json
from pathlib import Path
import ssl
import sys
from urllib.parse import urlsplit
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "deploy"))
from load_acceptance import HOST, TLSConnection


def run(candidate, ca, mode):
    port = {"r3": 28449, "r4": 28459}[candidate]
    connection = TLSConnection(HOST, port, timeout=20, context=ssl.create_default_context(cafile=ca))
    token = None

    def request(method, path, status, *, body=None, key=None, revision=None):
        headers = {"Host": f"{HOST}:{port}", "X-Client-Platform": "android"}
        if token:
            headers["Authorization"] = "Bearer " + token
        if key:
            headers["Idempotency-Key"] = key
        if revision is not None:
            headers["X-Car-Revision"] = str(revision)
        if body is not None:
            headers["Content-Type"] = "application/json"
        connection.request(method, path, headers=headers, body=json.dumps(body) if body is not None else None)
        response = connection.getresponse()
        payload = response.read()
        if response.status != status:
            raise RuntimeError(f"{method} returned {response.status}, expected {status}")
        media = response.headers.get_content_type()
        if media == "application/json":
            return json.loads(payload), response.headers
        if media == "image/jpeg":
            assert payload.startswith(b"\xff\xd8\xff")
        return media, response.headers

    try:
        assert request("GET", "/demo-showcase.html", 200)[0] == "text/html"
        token = request("POST", "/api/session", 201)[0]["token"]
        cars, headers = request("GET", "/api/cars", 200)
        assert cars == [] and headers.get("X-Product-Analytics") == (mode if candidate == "r4" else None)
        root = Path(__file__).resolve().parents[1]
        snapshots = json.loads((root / "shared/fixtures/import-snapshots.json").read_text(encoding="utf-8"))
        first = None
        for index, listing in enumerate(snapshots[:6], 1):
            body = {"url": f"https://auto.drom.ru/demo/{990000000 + index}.html"}
            key = str(uuid4())
            car, _ = request("POST", "/api/cars/import", 201, body=body, key=key)
            picture = car["listing"]["image_url"]
            assert picture == listing["image_url"]
            url = urlsplit(picture)
            assert url.scheme == "https" and url.netloc == "assets.example.test"
            assert url.path.startswith("/demo/vehicles/") and not url.query and not url.fragment
            assert request("GET", url.path, 200)[0] == "image/jpeg"
            if first is None:
                first = car
                assert request("POST", "/api/cars/import", 201, body=body, key=key)[0] == car
        assert first
        path = "/api/cars/" + first["id"] + "/legal"
        change = {"status": "found", "categories": ["pledge"], "comment": "Synthetic Android check"}
        key = str(uuid4())
        revision = first["revision"]
        saved, _ = request("PUT", path, 200, body=change, key=key, revision=revision)
        assert request("PUT", path, 200, body=change, key=key, revision=revision)[0] == saved
        assert request("PUT", path, 409, body=change, key=str(uuid4()), revision=revision)[0]["code"] == "revision_conflict"
        assert len(request("GET", "/api/cars", 200)[0]) == 6
        print(f"{candidate} analytics={mode}: HTTPS, 6 imports, 6 JPEG, write, replays and revision verified.")
    finally:
        connection.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", choices=("r3", "r4"))
    parser.add_argument("--ca", required=True)
    parser.add_argument("--mode", choices=("off", "on"), default="off")
    args = parser.parse_args()
    run(args.candidate, args.ca, args.mode)
