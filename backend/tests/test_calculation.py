import json
from pathlib import Path

import pytest

from app.models import Benefit, Car, Expense
from app.services.calculation import compare


VECTORS = Path(__file__).resolve().parents[2] / "shared/fixtures/calculation-tests.json"


@pytest.fixture(params=json.loads(VECTORS.read_text("utf-8")), ids=lambda case: case["name"])
def case(request):
    return request.param


def assert_comparison(result, case):
    expected = case["expected"]
    assert result["items"] == expected["items"]
    assert {warning["code"] for warning in result["warnings"]} == set(expected["warning_codes"])
    assert result["provisional"] is expected["provisional"]


def test_shared_calculation_vectors(case):
    cars = [
        Car(
            id=row["id"],
            price=row["price"],
            expenses_reviewed=row["expenses_reviewed"],
            benefits_reviewed=row["benefits_reviewed"],
            expenses=[Expense(**expense) for expense in row["expenses"]],
            benefits=[Benefit(**benefit) for benefit in row["benefits"]],
        )
        for row in case["cars"]
    ]
    assert_comparison(compare(cars).model_dump(), case)
