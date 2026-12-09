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


def economic_fixture_v2(detail):
    """Reuse the frozen 1.0 demo data and its known purchase and comparative totals."""
    old = detail["economy"]
    purchase = old["price_after_bargain"]
    target = old["listing_price"] - old["expenses_total"] + old["benefits_total"]
    negotiation = {"negotiated_price": purchase if old["bargain"] else None,
                   "seller_discount": old["bargain"] or None}
    economy = {name: value for name, value in old.items() if name not in ("bargain", "price_after_bargain")}
    economy.update(purchase_price=purchase, target_purchase_price=target, target_price_gap=purchase - target,
                   is_provisional=old["unpriced_expense_count"] > 0, green_tag_amount=old["benefits_total"])
    return detail | {
        "negotiation": negotiation, "economy": economy,
        "body_parts": [part | {"work_kind": "repair" if part["repair_required"] else None}
                       for part in detail["body_parts"]],
        "body_summary": detail["body_summary"] | {"replacement_required_count": 0},
        "defects": [defect | {"requires_remediation": True} for defect in detail["defects"]],
    }
