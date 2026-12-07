"""On-demand CSV and retention commands for the dedicated Compose database."""
import argparse
from collections import Counter
import csv
from datetime import datetime, timedelta, timezone
from io import StringIO
from itertools import groupby
from pathlib import Path
import re
from statistics import median
import subprocess
import sys

if __package__:
    from .backup import Failure, PROJECT, compose
else:
    from backup import Failure, PROJECT, compose


STUDY = re.compile(r"(pilot|study)[0-9]{2,6}")
FLAGS = """
SET ROLE drom_analytics_reader;
SET statement_timeout = '15s';
SET lock_timeout = '250ms';
SET timezone = 'UTC';
"""
FETCH = FLAGS + """
COPY (
 SELECT e.pseudonym, e.event, e.event_id, e.occurred_at, e.platform,
        e.feature, e.error, e.car_count_class, label.study, label.participant
 FROM public.product_analytics_events e
 LEFT JOIN public.product_analytics_events label
   ON label.pseudonym = e.pseudonym AND label.event = 'app_opened'
 WHERE e.occurred_at >= :'start'::timestamptz AND e.occurred_at < :'end'::timestamptz
   AND (:'study' = '' OR label.study = :'study')
   AND (:'platform' = '' OR e.platform = :'platform')
 ORDER BY e.pseudonym, e.occurred_at, e.event, e.event_id
) TO STDOUT WITH (FORMAT CSV, HEADER);
"""
CURATE = """
SET ROLE drom_analytics_curator;
SET statement_timeout = '15s';
SET lock_timeout = '250ms';
"""
PURGE = CURATE + """
WITH expired_starts AS (
 SELECT pseudonym FROM public.product_analytics_events
 WHERE event = 'app_opened' AND occurred_at < now() - interval '90 days'
), removed AS (
 DELETE FROM public.product_analytics_events
 WHERE occurred_at < now() - interval '90 days'
    OR pseudonym IN (SELECT pseudonym FROM expired_starts)
 RETURNING 1
)
SELECT count(*) FROM removed;
"""
ERASE_STUDY = CURATE + """
WITH cohort AS (
 SELECT pseudonym FROM public.product_analytics_events WHERE event = 'app_opened' AND study = :'study'
), removed AS (
 DELETE FROM public.product_analytics_events WHERE pseudonym IN (SELECT pseudonym FROM cohort)
 RETURNING 1
)
SELECT count(*) FROM removed;
"""


def stamp(value):
    try:
        date = datetime.fromisoformat(value)
        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)
        return date.astimezone(timezone.utc)
    except ValueError as error:
        raise argparse.ArgumentTypeError("Use an ISO date or timestamp") from error


def study_code(value):
    if not STUDY.fullmatch(value):
        raise argparse.ArgumentTypeError("Expected pilotNN or studyNN")
    return value


def db_query(args, query, **variables):
    # Docker-host operator authenticates as drom; every query then SET ROLEs
    # to the scoped NOLOGIN reader or curator. No password in process arguments.
    shell = (
        'PGPASSWORD=$(cat /run/secrets/postgres_password); export PGPASSWORD; '
        'export PGCONNECT_TIMEOUT=5 PGAPPNAME=drom_product_analytics; '
        'exec psql -XqAt -h 127.0.0.1 -U drom -d drom_profit -w -v ON_ERROR_STOP=1 "$@"'
    )
    command = compose(args) + ["exec", "-T", "postgres", "sh", "-ec", shell, "analytics"]
    for key, value in variables.items():
        command.extend(["-v", f"{key}={value}"])
    result = subprocess.run(command, input=query, capture_output=True, encoding="utf-8", timeout=25, check=False)
    if result.returncode:
        raise Failure("analytics_database_query_failed")
    return result.stdout


def session_stats(events):
    times = [stamp(row["occurred_at"]) for row in events if row["event"] != "session_created"]
    start = next((stamp(row["occurred_at"]) for row in events if row["event"] == "app_opened"), None)
    successes = {row["event_id"]: row for row in events if row["event"] == "import_succeeded"}
    failures = {row["event_id"]: row["error"] for row in events
                if row["event"] == "import_failed" and row["event_id"] not in successes}
    submitted = {row["event_id"] for row in events if row["event"] == "import_submitted"}
    opened = Counter(row["feature"] for row in events if row["event"] == "feature_opened")
    saved = Counter(row["feature"] for row in events if row["event"] == "feature_saved")
    first_import = min((stamp(row["occurred_at"]) for row in successes.values()), default=None)
    first_save = next((stamp(row["occurred_at"]) for row in events if row["event"] == "feature_saved"), None)

    def since_start(action):
        return round((action - start).total_seconds(), 3) if start and action and action >= start else None

    platforms = {row["platform"] for row in events}
    return dict(
        study=events[0]["study"], participant=events[0]["participant"],
        platform="mixed" if len(platforms) > 1 else platforms.pop(),
        created=any(row["event"] == "session_created" for row in events),
        start=start.isoformat() if start else None,
        first_import=first_import.isoformat() if first_import else None,
        first_import_seconds=since_start(first_import), first_save_seconds=since_start(first_save),
        attempts=len(submitted | successes.keys() | failures.keys()), added=len(successes), failed=len(failures),
        errors=Counter(failures.values()), reached_two=any(row["car_count_class"] == "2" for row in successes.values()),
        feature_opens=opened, feature_saves=saved, features=len(opened.keys() | saved.keys() | ({"add_car"} if successes else set())),
        span_seconds=round((times[-1] - times[0]).total_seconds(), 3) if len(times) > 1 else None,
        active_seconds=round(sum(min(60, (later - earlier).total_seconds())
                                 for earlier, later in zip(times, times[1:])), 3) if len(times) > 1 else None,
    )


def safe_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    if isinstance(value, str) and value.startswith(("\t", "\r", "\n")):
        return "'" + value
    return value


def export_csv(stats, mode, stream):
    writer = csv.writer(stream)
    if mode == "participants":
        fields = (
            "study", "participant", "platform", "start", "first_import", "first_import_seconds",
            "first_save_seconds", "attempts", "added", "failed", "reached_two", "features",
            "span_seconds", "active_seconds",
        )
        writer.writerow(fields)
        for row in sorted(stats, key=lambda row: (row["study"], row["participant"], row["start"] or "")):
            writer.writerow(safe_cell(row[key]) for key in fields)
        return

    writer.writerow(("metric", "dimension", "value", "denominator", "unit"))

    def emit(metric, value, *, key="", total="", unit="count"):
        writer.writerow((metric, safe_cell(key), value, total, unit))

    def ratio(metric, count, total):
        emit(metric + "_count", count, total=total)
        emit(metric + "_rate", round(100 * count / total, 2) if total else None, total=total, unit="percent")

    cohort = [row for row in stats if row["start"]]
    attempts = sum(row["attempts"] for row in stats)
    imports = sum(row["added"] for row in stats)
    failures = sum(row["failed"] for row in stats)
    emit("sessions_observed", len(stats))
    emit("sessions_created", sum(row["created"] for row in stats))
    emit("interactions_started", len(cohort))
    emit("imports_submitted", attempts)
    emit("cars_added", imports)
    emit("imports_failed", failures)
    emit("imports_without_outcome", attempts - imports - failures)
    ratio("successful_imports", imports, attempts)
    ratio("interactions_with_import", sum(row["added"] > 0 for row in cohort), len(cohort))
    ratio("interactions_with_two_cars", sum(row["reached_two"] for row in cohort), len(cohort))
    for metric in ("first_import_seconds", "first_save_seconds", "span_seconds", "active_seconds"):
        sample = [row[metric] for row in stats if row[metric] is not None]
        emit("median_" + metric, median(sample) if sample else None, total=len(sample), unit="seconds")
    for metric in ("feature_opens", "feature_saves", "errors"):
        counts = sum((row[metric] for row in stats), Counter())
        if metric == "feature_saves" and imports:
            counts["add_car"] = imports
        for key, count in sorted(counts.items()):
            emit(metric, count, key=key)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--compose-file", type=Path, action="append")
    commands = parser.add_subparsers(dest="action", required=True)
    export = commands.add_parser("export")
    export.add_argument("--from", type=stamp, dest="start", required=True)
    export.add_argument("--to", type=stamp, dest="end", required=True)
    export.add_argument("--study", type=study_code)
    export.add_argument("--platform", choices=("web", "android", "unknown"), default="")
    export.add_argument("--mode", choices=("aggregate", "participants"), required=True)
    export.add_argument("--output", type=Path)
    purge = commands.add_parser("purge-expired")
    purge.add_argument("--apply", action="store_true", required=True)
    erase = commands.add_parser("erase-study")
    erase.add_argument("--study", type=study_code, required=True)
    erase.add_argument("--apply", action="store_true", required=True)
    args = parser.parse_args()
    if not re.fullmatch(PROJECT, args.project):
        parser.error("Invalid Compose project")
    try:
        if args.action == "export":
            if not timedelta(0) < args.end - args.start <= timedelta(days=90):
                parser.error("The range must be positive and no longer than 90 days")
            raw = db_query(args, FETCH, start=args.start.isoformat(), end=args.end.isoformat(),
                           study=args.study or "", platform=args.platform)
            stats = [session_stats(list(group)) for _, group in groupby(
                csv.DictReader(StringIO(raw)), key=lambda row: row["pseudonym"]
            )]
            if args.output:
                with args.output.open("x", encoding="utf-8-sig", newline="") as stream:
                    export_csv(stats, args.mode, stream)
            else:
                export_csv(stats, args.mode, sys.stdout)
        elif args.action == "purge-expired":
            print(db_query(args, PURGE).strip())
        else:
            print(db_query(args, ERASE_STUDY, study=args.study).strip())
    except (Failure, OSError, subprocess.TimeoutExpired) as error:
        print(f"Analytics operation failed ({type(error).__name__})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
