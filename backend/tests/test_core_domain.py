"""Contract examples and source lifecycle for the PostgreSQL aggregate command layer."""

import json
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

from app.domain import DomainError, PARTS, initial_detail, mutate, refresh
from core_http_helpers import economic_fixture_v2


FIXTURES = Path(__file__).resolve().parents[2] / "shared/fixtures"


def fixture(name):
    return json.loads((FIXTURES / (name + ".json")).read_text())


@pytest.fixture
def car():
    return initial_detail(str(uuid4()), fixture("import-snapshots")[0])


def apply(car, operation, body=None, **params):
    return mutate(car, operation, params, body or {})


def test_partial_import():
    expected = economic_fixture_v2(fixture("import-clean-partial"))
    actual = initial_detail(expected["id"], expected["listing"], expected["created_at"])
    assert actual == expected


@pytest.mark.parametrize("detail", fixture("comparison-six") + [fixture("negative-total")])
def test_economic_examples(detail):
    expected = economic_fixture_v2(detail)
    actual = deepcopy(expected)
    del actual["body_summary"], actual["effective_characteristics"], actual["has_user_records"], actual["economy"]
    refresh(actual, expected["negotiation"]["negotiated_price"])
    assert actual == expected


@pytest.mark.parametrize("case", fixture("override-vectors"), ids=lambda v: v["case"])
def test_override_dictionary(car, case, monkeypatch):
    # The vector's future-year example is relative to the fixture contract date.
    from datetime import datetime
    class FixtureClock(datetime):
        @classmethod
        def now(cls, tz):
            return cls(2026, 12, 1, tzinfo=tz)
    monkeypatch.setattr("app.domain.datetime", FixtureClock)
    field = case["field"]
    if case["accepted"]:
        updated, _ = apply(car, "putOverride", case["body"], field=field)
        assert updated["effective_characteristics"][field] == case["body"]["value"]
        assert updated["listing"] == car["listing"]
        restored, _ = apply(updated, "deleteOverride", field=field)
        assert restored["effective_characteristics"] == car["effective_characteristics"]
    else:
        with pytest.raises(DomainError):
            apply(car, "putOverride", case["body"], field=field)


@pytest.mark.parametrize("case", [case for case in fixture("validation-vectors") if case["schema"] not in ("LinkedAmountInput", "BargainInput")])
def test_validation_vectors(car, case):
    operation = {"ReportInput": "putReport", "BodyPartInput": "putBodyPart",
                 "LegalCheckInput": "putLegal"}[case["schema"]]
    if case["expected_reason"] is None:
        apply(car, operation, case["body"], part_id="roof")
    else:
        with pytest.raises(DomainError) as error:
            apply(car, operation, case["body"], part_id="roof")
        assert error.value.field_errors[0]["reason"] == case["expected_reason"]


def test_decimal_before_rounding(car):
    with pytest.raises(DomainError):
        apply(car, "putOverride", {"value": Decimal("1.2340000000000000000000000000000000001")}, field="engine_volume_l")
    after, _ = apply(car, "putOverride", {"value": Decimal("1.23400")}, field="engine_volume_l")
    assert type(after["effective_characteristics"]["engine_volume_l"]) is float


def test_defect_lifecycle_and_rollback(car):
    body = {"title": "Осмотр тормозов", "severity": "unknown", "comment": "заметка"}
    after, _ = apply(car, "createDefect", body)
    defect = after["defects"][0]["id"]
    expense = after["expenses"][0]["id"]
    after, _ = apply(after, "setExpenseAmount", {"amount": 0}, item_id=expense)
    after, _ = apply(after, "setExpenseInclusion", {"included": False}, item_id=expense)
    after, _ = apply(after, "updateDefect", body | {"title": "Новый заголовок", "comment": None}, item_id=defect)
    assert after["expenses"] == [dict(id=expense, technical_defect_id=defect, body_part_id=None, source_comment=None,
                                       title="Новый заголовок", amount=0, included=False, origin="technical_defect")]
    no_change, _ = apply(after, "setExpenseAmount", {"amount": 0}, item_id=expense)
    assert no_change == after
    reset, losses = apply(after, "deleteDefect", item_id=defect)
    assert len(losses) == 1 and losses[0]["amount"] == 0 and not losses[0]["included"]
    assert reset["technical_status"] == "unchecked" and not reset["expenses"]
    assert after["technical_status"] == "found"
    with pytest.raises(DomainError) as error:
        apply(car, "deleteDefect", item_id=defect)
    assert error.value.status == 404


def test_six_benefits_and_body_repair(car):
    updated, _ = apply(car, "putOverride", {"value": "yes"}, field="sunroof")
    for operation in ("putLegal", "putUsage"):
        updated, _ = apply(updated, operation, {"status": "clear", "categories": []})
    for operation in ("putAccidentStatus", "putTechnicalStatus"):
        updated, _ = apply(updated, operation, {"status": "clear"})
    body = {"status": "original", "repair_required": False, "paint_thickness_um": None}
    for key in PARTS:
        updated, _ = apply(updated, "putBodyPart", body, part_id=key)
    assert updated["economy"]["included_benefit_count"] == 6 and updated["body_summary"]["all_clear"]
    body_benefit = next(row["id"] for row in updated["benefits"] if row["source_key"] == "body_clear")
    updated, _ = apply(updated, "setBenefitAmount", {"amount": 10}, item_id=body_benefit)
    repaired, losses = apply(updated, "putBodyPart", body | {"repair_required": True}, part_id="roof")
    assert len(losses) == 1 and losses[0]["key"] == body_benefit
    assert repaired["body_summary"]["normal_count"] == 12 and len(repaired["expenses"]) == 1
    restored, _ = apply(repaired, "putBodyPart", body, part_id="roof")
    benefit = next(row for row in restored["benefits"] if row["source_key"] == "body_clear")
    assert benefit["id"] != body_benefit and benefit["amount"] is None


def test_group_cap_counts_excluded_sources(car):
    car, _ = apply(car, "createDefect", {"title": "Подвеска", "severity": "moderate"})
    expense_id = car["expenses"][0]["id"]
    car, _ = apply(car, "setExpenseAmount", {"amount": 10**12}, item_id=expense_id)
    car, _ = apply(car, "setExpenseInclusion", {"included": False}, item_id=expense_id)
    original = deepcopy(car)
    with pytest.raises(DomainError) as error:
        apply(car, "createExpense", {"title": "Замена", "amount": 1})
    assert error.value.code == "amount_out_of_range" and car == original
