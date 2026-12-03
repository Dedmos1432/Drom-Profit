"""Helpers for requests against a private, migrated PostgreSQL test schema."""
import json
from pathlib import Path
from uuid import uuid4

SNAPSHOTS = json.loads((Path(__file__).resolve().parents[2] / "shared/fixtures/import-snapshots.json").read_text())


def command_headers(owner, revision=None, key=None, token=None):
    result = owner | {"Idempotency-Key": key or str(uuid4())}
    if revision is not None:
        result["X-Car-Revision"] = str(revision)
    if token is not None:
        result["X-Confirmation-Token"] = token
    return result


def import_car(client, owner, index=0, key=None):
    result = client.post("/api/cars/import", headers=command_headers(owner, key=key),
                         json={"url": SNAPSHOTS[index]["listing_url"]})
    assert result.status_code == 201, result.text
    return result.json()


def command(client, owner, detail, method, suffix="", body=None, key=None, token=None):
    return client.request(method, "/api/cars/" + detail["id"] + suffix,
                          headers=command_headers(owner, detail["revision"], key, token), json=body)
