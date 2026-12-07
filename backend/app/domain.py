"""Car aggregate commands. Callers hold the owner-scoped car lock until commit."""

import json
import re
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from app.formats import validate_uri

LIMIT = 10**12
FIELDS = json.loads((Path(__file__).resolve().parents[2] / "shared/override-fields.json").read_text())["fields"]
PARTS = {
    "front-bumper": "переднего бампера", "hood": "капота",
    "front-left-fender": "переднего левого крыла", "front-right-fender": "переднего правого крыла",
    "rear-left-door": "задней левой двери", "front-right-door": "передней правой двери",
    "rear-right-door": "задней правой двери", "rear-left-fender": "заднего левого крыла",
    "rear-right-fender": "заднего правого крыла", "roof": "крыши", "trunk-lid": "крышки багажника",
    "rear-bumper": "заднего бампера", "front-left-door": "передней левой двери",
}
BENEFIT_TITLES = {
    "sunroof": "Наличие люка", "accidents_clear": "ДТП не обнаружены",
    "legal_clear": "Юридические риски не обнаружены",
    "usage_clear": "Негативные особенности эксплуатации не выявлены",
    "body_clear": "Кузов без замечаний", "technical_clear": "Техническое состояние без замечаний",
}
CATEGORIES = {
    "legal": ("registration_restrictions", "pledge", "arrest", "wanted", "document_issues", "other"),
    "usage": ("taxi", "carsharing", "commercial", "driving_school", "other"),
}
COLLECTIONS = {
    "Note": "notes", "Defect": "defects", "Accident": "accidents",
    "Expense": "expenses", "Benefit": "benefits",
}
STATUS_FIELDS = {"accidents": "accident_status", "defects": "technical_status"}


class DomainError(Exception):
    def __init__(self, status, code, message, field_errors=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.field_errors = field_errors or []


def invalid(field, reason="invalid_value", code="validation_error"):
    message = "Проверьте значение поля."
    raise DomainError(422, code, message, [{"field": field, "reason": reason, "message": message}])


def lookup(rows, value, key="id"):
    for row in rows:
        if row[key] == value:
            return row
    raise DomainError(404, "not_found", "Запись не найдена.")


def collection_for(operation):
    return next((name for suffix, name in COLLECTIONS.items() if suffix in operation), None)


def check_target(detail, operation, params):
    if "item_id" in params:
        lookup(detail[collection_for(operation)], str(params["item_id"]))
    elif operation == "deleteOverride":
        lookup(detail["overrides"], params["field"], "field")


def money(value):
    if value is None:
        return
    if type(value) is not int:
        invalid("amount", "invalid_integer")
    if value < 0:
        invalid("amount", "invalid_negative")
    if value > LIMIT:
        invalid("amount", "out_of_range", "amount_out_of_range")


def measurement(value, field, maximum, positive=False):
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        invalid(field, "invalid_type")
    number = Decimal(str(value))
    if not number.is_finite() or not 0 <= number <= maximum or (positive and number == 0):
        invalid(field, "out_of_range")
    # Inspect the coefficient without rounding under the active Decimal context.
    _, digits, exponent = number.as_tuple()
    if exponent < -3 and any(digits[exponent + 3:]):
        invalid(field, "out_of_range")
    return float(number)


def override_value(field, value):
    if field not in FIELDS:
        invalid("field")
    rule = FIELDS[field]["json_schema"]
    if rule["type"] == "number":
        return measurement(value, "value", rule["maximum"], positive=True)
    if rule["type"] == "integer":
        if type(value) is not int:
            invalid("value", "invalid_integer")
        upper = datetime.now(timezone.utc).year if field == "year" else rule["maximum"]
        if not rule["minimum"] <= value <= upper:
            invalid("value", "out_of_range")
    elif not isinstance(value, str) or not value.strip() or len(value) > rule.get("maxLength", 500):
        invalid("value")
    if "enum" in rule and value not in rule["enum"]:
        invalid("value")
    return value


def report_url(url):
    try:
        validate_uri(url)
        address = urlsplit(url)
        host = address.hostname
        if not host or address.username is not None or address.scheme not in {"http", "https"}:
            raise ValueError
        if address.port is not None and address.port < 0:
            raise ValueError
        if ":" in host:
            ip_address(host)
        elif len(host) > 253 or not all(
            re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label, re.I)
            for label in host.removesuffix(".").split(".")
        ):
            raise ValueError
    except (ValueError, TypeError):
        invalid("url", "invalid_format")
    return url


def empty_part(part_id):
    return dict(part_id=part_id, status="unchecked", repair_required=False, paint_thickness_um=None, comment=None)


def initial_detail(car_id, snapshot, created_at=None):
    if created_at is None:
        created_at = datetime.now(timezone.utc)
    if isinstance(created_at, datetime):
        created_at = created_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    detail = dict(
        id=str(car_id), revision=1, created_at=created_at, listing=deepcopy(snapshot),
        overrides=[], report_url=None, accident_status="unchecked", accidents=[],
        technical_status="unchecked", defects=[], notes=[], expenses=[], benefits=[],
        body_parts=[empty_part(part) for part in PARTS],
        legal=dict(status="unchecked", categories=[], comment=None),
        usage=dict(status="unchecked", categories=[], comment=None),
    )
    refresh(detail, None)
    return detail


def economy(price, negotiated_price, expenses, benefits):
    for group in (expenses, benefits):
        if sum(row["amount"] or 0 for row in group) > LIMIT:
            invalid("amount", "out_of_range", "amount_out_of_range")
    included_expenses = [row for row in expenses if row["included"]]
    included_benefits = [row for row in benefits if row["included"]]
    costs = sum(row["amount"] or 0 for row in included_expenses)
    value = sum(row["amount"] or 0 for row in included_benefits)
    purchase = price if negotiated_price is None else negotiated_price
    acquisition = purchase + costs
    target = price - costs + value
    unpriced = sum(row["amount"] is None for row in included_expenses)
    return dict(
        listing_price=price, purchase_price=purchase, expenses_total=costs,
        acquisition_cost=acquisition, benefits_total=value, comparison_total=acquisition - value,
        target_purchase_price=target, target_price_gap=purchase - target,
        is_provisional=unpriced > 0, unpriced_expense_count=unpriced,
        included_expense_count=len(included_expenses), included_benefit_count=len(included_benefits),
        expense_count=len(expenses), benefit_count=len(benefits), green_tag_amount=value,
        red_tag_amount=costs,
    )


def sync_linked(rows, wanted, identity):
    # Preserve the order (and therefore the creation order) of all surviving rows.
    kept = []
    for row in rows:
        if row["origin"] != "manual":
            source = wanted.pop(identity(row), None)
            if source is None:
                continue
            row.update(source)
        kept.append(row)
    for source in wanted.values():
        kept.append(dict(id=str(uuid4()), amount=None, included=True, **source))
    rows[:] = kept


def refresh(detail, negotiated_price):
    effective = dict(detail["listing"]["characteristics"])
    effective.update({entry["field"]: entry["value"] for entry in detail["overrides"]})
    detail["effective_characteristics"] = effective
    parts = detail["body_parts"]
    counts = Counter(p["status"] for p in parts)
    normal = sum(p["status"] == "original" and not p["repair_required"] for p in parts)
    detail["body_summary"] = dict(
        checked_count=len(parts) - counts["unchecked"], normal_count=normal, painted_count=counts["painted"],
        replaced_count=counts["replaced"], repair_count=sum(p["repair_required"] for p in parts), all_clear=normal == 13,
    )
    expenses = {
        ("technical_defect", row["id"]): dict(origin="technical_defect", title=row["title"],
            source_comment=row["comment"], technical_defect_id=row["id"], body_part_id=None)
        for row in detail["defects"]
    }
    for part in parts:
        if part["repair_required"]:
            key = part["part_id"]
            expenses["body_repair", key] = dict(origin="body_repair", title="Ремонт " + PARTS[key],
                source_comment=part["comment"], technical_defect_id=None, body_part_id=key)
    sync_linked(detail["expenses"], expenses, lambda row: (row["origin"], row["technical_defect_id"] or row["body_part_id"]))
    conditions = dict(
        sunroof=effective["sunroof"] == "yes", accidents_clear=detail["accident_status"] == "clear",
        legal_clear=detail["legal"]["status"] == "clear", usage_clear=detail["usage"]["status"] == "clear",
        body_clear=normal == 13, technical_clear=detail["technical_status"] == "clear",
    )
    benefits = {key: dict(origin="automatic", source_key=key, title=BENEFIT_TITLES[key])
                for key, active in conditions.items() if active}
    sync_linked(detail["benefits"], benefits, lambda row: row["source_key"])
    price = detail["listing"]["price"]
    detail["negotiation"] = dict(negotiated_price=negotiated_price,
                                 seller_discount=None if negotiated_price is None else price - negotiated_price)
    detail["economy"] = economy(price, negotiated_price, detail["expenses"], detail["benefits"])
    detail["has_user_records"] = any((
        detail["overrides"], detail["notes"], detail["expenses"], detail["benefits"], negotiated_price is not None,
        detail["body_summary"]["checked_count"], detail["accident_status"] != "unchecked",
        detail["technical_status"] != "unchecked", detail["legal"]["status"] != "unchecked",
        detail["usage"]["status"] != "unchecked",
    ))


def set_override(detail, operation, field, body):
    overrides = {entry["field"]: entry for entry in detail["overrides"]}
    if operation == "putOverride":
        overrides[field] = dict(field=field, value=override_value(field, body["value"]), comment=body.get("comment"))
    else:
        lookup(detail["overrides"], field, "field")
        del overrides[field]
    detail["overrides"] = [overrides[f] for f in FIELDS if f in overrides]


def set_inspection(detail, section, body):
    categories = body["categories"]
    status = body["status"]
    if len(set(categories)) != len(categories) or not set(categories).issubset(CATEGORIES[section]):
        invalid("categories")
    if bool(categories) != (status == "found"):
        invalid("categories", "incompatible_state")
    if status == "unchecked" and body.get("comment") is not None:
        invalid("comment", "incompatible_state")
    detail[section] = dict(status=status, comment=body.get("comment"),
                           categories=[key for key in CATEGORIES[section] if key in categories])


def set_part(detail, key, body):
    part = lookup(detail["body_parts"], key, "part_id")
    thickness = body["paint_thickness_um"]
    if thickness is not None:
        thickness = measurement(thickness, "paint_thickness_um", 100000)
    if body["status"] == "unchecked" and (
        body["repair_required"] or thickness is not None or body.get("comment") is not None
    ):
        invalid("status", "incompatible_state")
    part.update(body, paint_thickness_um=thickness, comment=body.get("comment"))


def edit_record(detail, operation, params, body):
    name = collection_for(operation)
    rows = detail[name]
    if operation.startswith("create"):
        item = dict(id=str(uuid4()), **body)
        if name == "defects":
            item.setdefault("comment", None)
        if name in {"expenses", "benefits"}:
            item.update(origin="manual", included=True)
            if name == "expenses":
                item.update(technical_defect_id=None, body_part_id=None, source_comment=None)
            else:
                item["source_key"] = None
        rows.append(item)
        if name in STATUS_FIELDS:
            detail[STATUS_FIELDS[name]] = "found"
        return
    item = lookup(rows, str(params["item_id"]))
    if name in {"expenses", "benefits"} and (item["origin"] == "manual") == operation.startswith("set"):
        invalid("item_id", "incompatible_state")
    if operation.startswith("delete"):
        rows.remove(item)
        if name in STATUS_FIELDS and not rows:
            detail[STATUS_FIELDS[name]] = "unchecked"
    else:
        item.update(body)
        if name == "defects":
            item["comment"] = body.get("comment")


def loss(kind, key, title, amount=None, included=None):
    return dict(kind=kind, key=key, title=title[:500], amount=amount, included=included)


def confirmation_items(before, after, operation):
    deleting = operation == "deleteCar"
    items = []
    required = deleting
    if deleting:
        listing = before["listing"]
        items.append(loss("car", before["id"], f"{listing['brand']} {listing['model']}"))

    for group, kind in (("expenses", "expense"), ("benefits", "benefit")):
        remaining = set() if deleting else {row["id"] for row in after[group]}
        for row in before[group]:
            if row["id"] in remaining or (row["origin"] == "manual" and not deleting):
                continue
            items.append(loss(kind, row["id"], row["title"], row["amount"], row["included"]))
            if kind == "expense" and row["amount"] is not None:
                required = True
            if kind == "benefit" and row["included"] and (row["amount"] or 0) > 0:
                required = True

    for section, label, command in (
        ("accidents", "Проверка ДТП", "putAccidentStatus"), ("defects", "Техническое состояние", "putTechnicalStatus"),
        ("legal", "Юридическая проверка", "putLegal"), ("usage", "История эксплуатации", "putUsage"),
    ):
        if not deleting and command != operation:
            continue
        structured = section in CATEGORIES
        previous = before[section]["status"] if structured else before[STATUS_FIELDS[section]]
        current = after[section]["status"] if structured else after[STATUS_FIELDS[section]]
        if previous == "unchecked" or (not deleting and current == previous):
            continue
        comment_lost = (
            structured and not deleting
            and before[section]["comment"] is not None and after[section]["comment"] is None
        )
        if not deleting and current == "found" and not comment_lost:
            continue
        required = True
        items.append(loss("inspection", section, label))
        if comment_lost:
            items.append(loss("inspection", section + ".comment", "Комментарий к проверке"))
        if structured:
            for category in before[section]["categories"]:
                items.append(loss(section + "_category", category, category))
        else:
            for row in before[section]:
                kind = "defect" if section == "defects" else "accident"
                title = row.get("title") or row.get("date_or_period") or row.get("description") or "ДТП"
                items.append(loss(kind, row["id"], title))
    if deleting:
        for part in before["body_parts"]:
            if part["status"] != "unchecked":
                items.append(loss("body_part", part["part_id"], "Осмотр " + PARTS[part["part_id"]]))
    return items if required else []


def mutate(detail, operation, params, body):
    """Apply one validated command to a copy, including all effects for its confirmation plan."""
    check_target(detail, operation, params)
    after = deepcopy(detail)
    body = body or {}
    for key, value in body.items():
        if isinstance(value, str) and (not value.strip() or "\x00" in value):
            invalid(key)
    if "amount" in body:
        money(body["amount"])
    negotiated_price = detail["negotiation"]["negotiated_price"]
    if operation == "deleteCar":
        return after, confirmation_items(detail, after, operation)
    if operation in ("putOverride", "deleteOverride"):
        set_override(after, operation, params["field"], body)
    elif operation == "putNegotiation":
        negotiated_price = body["negotiated_price"]
        if negotiated_price > detail["listing"]["price"]:
            invalid("negotiated_price")
    elif operation == "deleteNegotiation":
        negotiated_price = None
    elif operation in ("putReport", "deleteReport"):
        after["report_url"] = report_url(body["url"]) if operation == "putReport" else None
    elif operation in ("putLegal", "putUsage"):
        set_inspection(after, operation[3:].lower(), body)
    elif operation in ("putAccidentStatus", "putTechnicalStatus"):
        group = "accidents" if operation == "putAccidentStatus" else "defects"
        if body["status"] == "found" and not after[group]:
            invalid("status", "incompatible_state")
        if body["status"] != "found":
            after[group] = []
        after[STATUS_FIELDS[group]] = body["status"]
    elif operation == "putBodyPart":
        set_part(after, params["part_id"], body)
    else:
        edit_record(after, operation, params, body)
    refresh(after, negotiated_price)
    if after != detail:
        after["revision"] += 1
    return after, confirmation_items(detail, after, operation)
