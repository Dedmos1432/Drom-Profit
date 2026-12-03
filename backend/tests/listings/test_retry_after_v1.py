from datetime import datetime
import json
from pathlib import Path

import pytest

from app.services.listings.retry_after import MAX_RETRY_AFTER_SECONDS, retry_after_seconds


VECTORS = json.loads((Path(__file__).resolve().parents[3] /
                      "shared/fixtures/retry-after-vectors.json").read_text())


@pytest.mark.parametrize("row", VECTORS, ids=lambda row: row["case"])
def test_worker_duration_for_shared_retry_after_vectors(row):
    retry = retry_after_seconds(row["header"], datetime.fromisoformat(row["now"]))
    assert max(retry if retry is not None else 60, row.get("existing_seconds", 0)) == row["expected"]


@pytest.mark.parametrize(("header", "seconds"), [
    ("0", 1), ("\t 00120 ", 120), ("9" * 10_000, MAX_RETRY_AFTER_SECONDS),
    ("9007199254740992", MAX_RETRY_AFTER_SECONDS), ("１２", None), ("5, 6", None),
    ("Tue, 01 Dec 2026 10:02:00 +0200", None),
    ("Tuesday, 01-Dec-26 10:02:00 GMT", 120), ("Tue Dec  1 10:02:00 2026", 120),
])
def test_header_edge_cases(header, seconds):
    now = datetime.fromisoformat("2026-12-01T10:00:00Z")
    assert retry_after_seconds(header, now) == seconds
