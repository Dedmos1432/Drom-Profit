from io import StringIO

from deploy.product_analytics import export_csv, safe_cell, session_stats


def row(at, kind, event_id="", **extra):
    return dict(pseudonym="synthetic", occurred_at=f"2026-12-07T10:{at}+00:00", event=kind,
                event_id=event_id, feature="", error="", study="pilot01", participant="R01",
                platform="web", car_count_class="") | extra


def test_replays_and_transient_failures_are_counted_per_attempt():
    stats = session_stats([
        row("00:00", "session_created"),
        row("00:01", "app_opened"),
        row("00:04", "import_submitted", "first"),
        row("00:06", "import_failed", "first", error="source_unavailable"),
        row("00:09", "import_succeeded", "first", car_count_class="2"),
        row("01:21", "import_failed", "second", error="invalid_url"),
        row("01:25", "feature_opened", feature="notes"),
        row("01:27", "feature_saved", feature="notes"),
    ])
    assert stats["attempts"] == 2 and stats["added"] == stats["failed"] == 1
    assert stats["reached_two"] and stats["first_import_seconds"] == 8
    assert stats["active_seconds"] == 74 and stats["first_save_seconds"] == 86
    assert stats["errors"] == {"invalid_url": 1}
    output = StringIO()
    export_csv([stats], "aggregate", output)
    assert "successful_imports_rate,,50.0,2,percent" in output.getvalue()


def test_missing_start_and_no_pseudonymous_id_in_export():
    stats = session_stats([row("00:09", "import_succeeded", "first", car_count_class="1")])
    assert stats["start"] is None and stats["first_import_seconds"] is None
    output = StringIO()
    export_csv([stats], "participants", output)
    assert "synthetic" not in output.getvalue() and "first," not in output.getvalue()
    assert "pilot01,R01,web,," in output.getvalue()


def test_formula_cells_are_neutralized():
    assert [safe_cell(value) for value in ("=x", "  +x", "-x", "@x", "\tx")] == [
        "'=x", "'  +x", "'-x", "'@x", "'\tx",
    ]
