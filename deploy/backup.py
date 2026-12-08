#!/usr/bin/env python3
"""Operator commands for encrypted PostgreSQL backups of one Drom Compose project."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys
import tempfile
import time
from uuid import uuid4


ARCHIVE = "postgres.dump.age"
MANIFEST = "manifest.json"
FORMAT = 1
BLOCK = 1024**2
SERVICES = ("backend", "nginx", "postgres", "redis")
SHA = r"[0-9a-f]{64}"
IMAGE_ID = "sha256:" + SHA
BUNDLE = r"drom-\d{8}T\d{6}Z-[0-9a-f]{12}"
PROJECT = r"[a-z0-9][a-z0-9_-]*"
HEAD = r"[a-zA-Z0-9_]{1,32}"
ROLE = {"backup": "drom_backup", "restore": "drom_migration"}
PG_SECRET = {
    "backup": "postgres_backup",
    "restore": "postgres_migration",
}
PG_EXEC = """export PGPASSWORD=$(cat "/run/secrets/$1") PGCONNECT_TIMEOUT=5 PGAPPNAME=drom_backup_recovery
test -n "$PGPASSWORD"
shift
exec "$@"
"""
DB_INFO = """
SELECT json_build_object('database',current_database(), 'user',current_user,
 'version',current_setting('server_version'), 'version_number',current_setting('server_version_num')::integer,
 'database_bytes',pg_database_size(current_database()),
 'revisions',(SELECT COALESCE(json_agg(version_num), '[]'::json) FROM public.alembic_version))
"""
RESTORE_GUARD = """
BEGIN;
SET LOCAL lock_timeout = '10s';
SELECT pg_advisory_xact_lock(1967967353, 812786101);
DO $drom_restore$
BEGIN
 IF current_database() <> 'drom_profit' OR current_user <> 'drom_migration'
 OR current_setting('server_version_num')::integer / 10000 <> 17
 OR NOT EXISTS (SELECT FROM pg_namespace WHERE nspname = 'public'
                 AND nspowner = 'drom_migration'::regrole)
 OR EXISTS (SELECT FROM pg_namespace WHERE nspname !~ '^pg_' AND nspname NOT IN ('public','information_schema'))
 OR EXISTS (SELECT FROM pg_class WHERE relnamespace = 'public'::regnamespace)
 OR EXISTS (SELECT FROM pg_proc WHERE pronamespace = 'public'::regnamespace)
 OR EXISTS (SELECT FROM pg_type WHERE typnamespace = 'public'::regnamespace)
 OR EXISTS (SELECT FROM pg_extension WHERE extname <> 'plpgsql')
 THEN RAISE EXCEPTION 'Drom restore requires a provisioned, empty PostgreSQL 17 project';
 END IF;
END
$drom_restore$;
"""


class Failure(Exception):
    """Report a stable stage code without echoing database or tool output."""


def utc_now():
    return datetime.now(timezone.utc)


def timestamp():
    return utc_now().isoformat(timespec="seconds")


def age_version():
    result = capture(["age", "--version"], "age_unavailable").strip()
    if not re.fullmatch(r"v?\d+\.\d+\.\d+", result):
        raise Failure("age_version_invalid")
    return result


def argument(pattern, message):
    def validate(value):
        if not re.fullmatch(pattern, value):
            raise argparse.ArgumentTypeError(message)
        return value
    return validate


@contextmanager
def lock(path):
    with open(path, "ab") as file:
        try:
            if os.name == "nt":
                import msvcrt
                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Failure("operation_locked") from None
        yield


@contextmanager
def child(args, **options):
    process = sp.Popen(args, stderr=sp.DEVNULL, **options)
    try:
        yield process
    finally:
        if process.poll() is None:
            process.kill()
        for pipe in (process.stdin, process.stdout):
            if pipe is not None:
                try:
                    pipe.close()
                except BrokenPipeError:
                    pass
        process.wait()


def capture(args, failure, *, timeout=30):
    result = sp.run(args, stdin=sp.DEVNULL, capture_output=True, timeout=timeout, check=False)
    if result.returncode:
        raise Failure(failure)
    return result.stdout.decode("utf-8").strip()


def fsync_dir(path):
    if os.name == "posix":
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def sync_file(file):
    file.flush()
    os.fsync(file.fileno())


def atomic_json(path, value):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            json.dump(value, file, ensure_ascii=True, indent=2, sort_keys=True)
            file.write("\n")
            sync_file(file)
            file.close()
            temporary.replace(path)
            fsync_dir(path.parent)
        finally:
            file.close()
            temporary.unlink(missing_ok=True)


def read_json(path):
    with path.open("rb") as file:
        raw = file.read(65537)
    if len(raw) > 65536:
        raise Failure("metadata_too_large")
    return json.loads(raw)


def digest(file):
    sha = hashlib.sha256()
    size = 0
    for block in iter(lambda: file.read(BLOCK), b""):
        size += len(block)
        sha.update(block)
    return sha.hexdigest(), size


def is_timestamp(value):
    return datetime.fromisoformat(value).utcoffset() is not None


def read_manifest(bundle, expected=None):
    if not re.fullmatch(BUNDLE, bundle.name) or not bundle.is_dir() or bundle.is_symlink():
        raise Failure("bundle_invalid")
    path = bundle / MANIFEST
    if not path.is_file() or path.is_symlink():
        raise Failure("manifest_invalid")
    with path.open("rb") as file:
        raw = file.read(65537)
    if len(raw) > 65536:
        raise Failure("metadata_too_large")
    manifest_sha = hashlib.sha256(raw).hexdigest()
    if expected is not None and manifest_sha != expected:
        raise Failure("manifest_digest_mismatch")
    value = json.loads(raw)
    if (value["id"] != bundle.name or value["format"] != FORMAT or value["result"] != "ok"
            or not re.fullmatch(SHA, value["sha256"]) or not re.fullmatch(r"[a-f0-9]{40}", value["git_sha"])
            or not re.fullmatch(PROJECT, value["source_project"]) or not re.fullmatch(HEAD, value["alembic_head"])
            or value["postgres_major"] != 17 or type(value["bytes"]) is not int or value["bytes"] < 1
            or type(value["database_bytes"]) is not int or value["database_bytes"] < 1
            or not all(is_timestamp(value[key]) for key in ("started_at", "finished_at"))
            or value["started_at"] > value["finished_at"] or set(value["images"]) != set(SERVICES)
            or not all(re.fullmatch(IMAGE_ID, ident) for ident in value["images"].values())):
        raise Failure("manifest_invalid")
    return value, manifest_sha


@contextmanager
def verified_bundle(bundle, expected=None):
    manifest, manifest_sha = read_manifest(bundle, expected)
    path = bundle / ARCHIVE
    if not path.is_file() or path.is_symlink():
        raise Failure("archive_invalid")
    with path.open("rb") as file:
        if digest(file) != (manifest["sha256"], manifest["bytes"]):
            raise Failure("archive_digest_mismatch")
        file.seek(0)
        yield manifest, manifest_sha, file


def compose(args):
    if not args.project or not args.env_file:
        raise Failure("project_and_env_required")
    result = ["docker", "compose", "-p", args.project, "--env-file", str(args.env_file)]
    for path in args.compose_file or [Path(__file__).with_name("compose.yaml")]:
        result.extend(("-f", str(path)))
    return result


def pg_command(cm, credential, tool, *options):
    return cm + ["exec", "-T", "postgres", "sh", "-ec", PG_EXEC, "drom-pg-tool", PG_SECRET[credential],
                 tool, "-h", "127.0.0.1", "-U", ROLE[credential], "-d", "drom_profit", "-w", *options]


def sql_info(cm, credential="backup"):
    query = pg_command(cm, credential, "psql", "-XAtq", "-v", "ON_ERROR_STOP=1", "-c", DB_INFO)
    info = json.loads(capture(query, "database_info_failed"))
    if info["database"] != "drom_profit" or info["user"] != ROLE[credential] or info["version_number"] // 10000 != 17:
        raise Failure("database_identity_mismatch")
    if len(info["revisions"]) != 1 or not re.fullmatch(HEAD, info["revisions"][0]):
        raise Failure("database_revision_invalid")
    return info


def image_id(reference):
    ident = capture(["docker", "image", "inspect", "--format", "{{.Id}}", reference], "image_unavailable")
    if not re.fullmatch(IMAGE_ID, ident):
        raise Failure("image_id_invalid")
    return ident


def running_images(cm):
    images = {}
    for service in SERVICES:
        container = capture(cm + ["ps", "-q", service], "compose_status_failed")
        if not re.fullmatch(SHA, container):
            raise Failure("source_service_unavailable")
        reference = capture(["docker", "container", "inspect", "--format", "{{.Image}}", container], "image_unavailable")
        images[service] = image_id(reference)
    return images


def configured_images(cm, services):
    config = json.loads(capture(cm + ["config", "--format", "json"], "compose_config_failed"))
    return {name: image_id(config["services"][name]["image"]) for name in services}


def require_inactive(cm):
    identifiers = capture(cm + ["ps", "--all", "-q", "nginx", "backend", "provision", "migrate"], "compose_status_failed")
    if identifiers:
        statuses = capture(["docker", "container", "inspect", "--format", "{{.State.Status}}",
                            *identifiers.split()], "compose_status_failed")
        if set(statuses.split()) - {"created", "exited", "dead"}:
            raise Failure("restore_services_active")


def sufficient_space(free, total, additional, reserve):
    if free < max((total * 15 + 99) // 100, reserve + additional):
        raise Failure("disk_low")


def spool_space(path, additional, args):
    usage = shutil.disk_usage(path)
    sufficient_space(usage.free, usage.total, additional, args.reserve_mib * BLOCK)


def postgres_space(cm, additional, args):
    result = capture(cm + ["exec", "-T", "postgres", "sh", "-ec", 'df -Pk "$PGDATA"'], "postgres_disk_unavailable")
    fields = result.splitlines()[-1].split()
    sufficient_space(int(fields[3]) * 1024, int(fields[1]) * 1024, additional, args.reserve_mib * BLOCK)


def dump_stream(cm, recipient, path):
    started = time.monotonic()
    size = 0
    dump = pg_command(cm, "backup", "pg_dump", "--format=custom", "--compress=1", "--lock-wait-timeout=5s")
    with path.open("xb") as file, child(["age", "-r", recipient], stdin=sp.PIPE, stdout=file) as encryption:
        with child(dump, stdout=sp.PIPE) as pg:
            try:
                for block in iter(lambda: pg.stdout.read(BLOCK), b""):
                    size += len(block)
                    encryption.stdin.write(block)
                dump_status = pg.wait()
                dump_end = time.monotonic()
                encryption.stdin.close()
            except BrokenPipeError:
                raise Failure("encrypt_failed") from None
            encrypted = encryption.wait()
        if dump_status or not size:
            raise Failure("dump_failed")
        if encrypted:
            raise Failure("encrypt_failed")
        sync_file(file)
    finished = time.monotonic()
    return size, {"dump": round(dump_end - started, 3), "encrypt_tail": round(finished - dump_end, 3),
                  "pipeline": round(finished - started, 3)}


@contextmanager
def stage_bundle(directory, identifier):
    if not re.fullmatch(BUNDLE, identifier):
        raise Failure("bundle_invalid")
    final_path = directory / identifier
    if final_path.exists():
        raise Failure("bundle_already_present")
    with tempfile.TemporaryDirectory(prefix=".partial-", dir=directory) as directory_name:
        stage = Path(directory_name)
        yield stage
        fsync_dir(stage)
        stage.rename(final_path)
        fsync_dir(directory)


def backup(args, _state):
    started_at = timestamp()
    cm = compose(args)
    info = sql_info(cm)
    images = running_images(cm)
    age = age_version()
    spool_space(args.spool, info["database_bytes"] + 64 * BLOCK, args)
    identifier = utc_now().strftime("drom-%Y%m%dT%H%M%SZ-") + uuid4().hex[:12]
    with stage_bundle(args.spool, identifier) as stage:
        compressed, times = dump_stream(cm, args.recipient, stage / ARCHIVE)
        if sql_info(cm)["revisions"] != info["revisions"]:
            raise Failure("schema_changed_during_backup")
        with (stage / ARCHIVE).open("rb") as file:
            sha, size = digest(file)
        manifest = {"id": identifier, "format": FORMAT, "result": "ok", "source_project": args.project,
                    "started_at": started_at, "finished_at": timestamp(), "application_version": args.version,
                    "git_sha": args.git_sha, "alembic_head": info["revisions"][0], "images": images,
                    "postgres_version": info["version"], "postgres_major": 17, "age_version": age,
                    "sha256": sha, "bytes": size, "database_bytes": info["database_bytes"],
                    "compressed_bytes": compressed, "seconds": times}
        atomic_json(stage / MANIFEST, manifest)
    _, manifest_sha = read_manifest(args.spool / identifier)
    return manifest | {"manifest_sha256": manifest_sha}


def check_mount(path, mount_point):
    if mount_point is not None:
        mount = mount_point.resolve()
        if not mount.is_mount() or not path.is_relative_to(mount):
            raise Failure("external_mount_unavailable")


def transfer(args, _state):
    started = time.monotonic()
    destination = args.destination.resolve()
    source = args.spool / args.bundle_id
    check_mount(destination, args.mount_point)
    if not destination.is_dir():
        raise Failure("transfer_destination_unavailable")
    if destination == args.spool.resolve() or destination.is_relative_to(args.home.resolve()):
        raise Failure("destination_must_be_separate")
    with lock(destination / ".drom-transfer.lock"), verified_bundle(source) as (manifest, manifest_sha, file):
        spool_space(destination, manifest["bytes"], args)
        final_bundle = destination / args.bundle_id
        if not final_bundle.exists():
            with stage_bundle(destination, args.bundle_id) as stage:
                with (stage / ARCHIVE).open("xb") as copied:
                    shutil.copyfileobj(file, copied, BLOCK)
                    sync_file(copied)
                # Reuse the validated bytes, preserving their external digest.
                with (stage / MANIFEST).open("xb") as copied:
                    copied.write((source / MANIFEST).read_bytes())
                    sync_file(copied)
                verify_copy(stage, manifest, manifest_sha)
        with verified_bundle(final_bundle, manifest_sha):
            pass
        fsync_dir(final_bundle)
        fsync_dir(destination)
    check_mount(destination, args.mount_point)
    return {"id": args.bundle_id, "manifest_sha256": manifest_sha, "sha256": manifest["sha256"],
            "mount_verified": args.mount_point is not None,
            "bytes": manifest["bytes"], "confirmed_at": timestamp(), "seconds": round(time.monotonic() - started, 3)}


def verify_copy(stage, manifest, manifest_sha):
    with (stage / MANIFEST).open("rb") as file:
        if digest(file)[0] != manifest_sha:
            raise Failure("copy_manifest_mismatch")
    with (stage / ARCHIVE).open("rb") as file:
        if digest(file) != (manifest["sha256"], manifest["bytes"]):
            raise Failure("copy_archive_mismatch")


def verify(args):
    with verified_bundle(args.bundle, args.expect_manifest) as (manifest, manifest_sha, file):
        if args.identity:
            result = sp.run(["age", "-d", "-i", str(args.identity)], stdin=file,
                            stdout=sp.DEVNULL, stderr=sp.DEVNULL, check=False)
            if result.returncode:
                raise Failure("decrypt_failed")
    return {"id": manifest["id"], "manifest_sha256": manifest_sha,
            "sha256": manifest["sha256"], "bytes": manifest["bytes"], "decrypted": bool(args.identity)}


def restore_stream(cm, encrypted, identity, head):
    started = time.monotonic()
    decode = cm + ["exec", "-T", "postgres", "pg_restore", "--format=custom", "--no-owner", "--no-acl", "--file=-"]
    apply = pg_command(cm, "restore", "psql", "-XqAt", "-v", "ON_ERROR_STOP=1")
    finish = f"""
DO $drom_head$
BEGIN
 IF (SELECT array_agg(version_num::text) FROM public.alembic_version) IS DISTINCT FROM ARRAY['{head}'::text]
 THEN RAISE EXCEPTION 'Drom restored Alembic revision mismatch';
 END IF;
END
$drom_head$;
REVOKE INSERT, UPDATE, DELETE ON public.alembic_version FROM drom_runtime;
REVOKE UPDATE, DELETE ON public.sessions FROM drom_runtime;
DO $analytics_restore$
BEGIN
 IF to_regclass('public.product_analytics_events') IS NOT NULL THEN
  REVOKE SELECT, UPDATE, DELETE ON public.product_analytics_events FROM drom_runtime;
  GRANT SELECT ON public.product_analytics_events TO drom_analytics_reader;
  GRANT SELECT, DELETE ON public.product_analytics_events TO drom_analytics_curator;
 END IF;
END
$analytics_restore$;
COMMIT;
"""
    with child(["age", "-d", "-i", str(identity)], stdin=encrypted, stdout=sp.PIPE) as age:
        with child(decode, stdin=age.stdout, stdout=sp.PIPE) as pg:
            age.stdout.close()
            with child(apply, stdin=sp.PIPE, stdout=sp.DEVNULL) as psql:
                try:
                    psql.stdin.write(RESTORE_GUARD.encode())
                    shutil.copyfileobj(pg.stdout, psql.stdin, BLOCK)
                    decoded = pg.wait()
                    decrypted = age.wait()
                    if decrypted:
                        raise Failure("decrypt_failed")
                    if decoded:
                        raise Failure("archive_decode_failed")
                    # An interrupted stage leaves the transaction uncommitted.
                    psql.stdin.write(finish.encode())
                    psql.stdin.close()
                except BrokenPipeError:
                    raise Failure("restore_transaction_failed") from None
                if psql.wait():
                    raise Failure("restore_transaction_failed")
    return round(time.monotonic() - started, 3)


def restore(args, _state):
    if args.project is None or args.confirm_empty_project != args.project:
        raise Failure("restore_project_confirmation_required")
    with verified_bundle(args.bundle, args.expect_manifest) as (manifest, manifest_sha, file):
        if args.project == manifest["source_project"]:
            raise Failure("restore_source_project_forbidden")
        if args.head != manifest["alembic_head"]:
            raise Failure("archive_schema_incompatible")
        cm = compose(args)
        require_inactive(cm)
        if configured_images(cm, SERVICES) != manifest["images"]:
            raise Failure("archive_images_incompatible")
        postgres_space(cm, manifest["database_bytes"] * 2 + 64 * BLOCK, args)
        seconds = restore_stream(cm, file, args.identity, args.head)
        if sql_info(cm)["revisions"] != [args.head]:
            raise Failure("restore_schema_verification_failed")
    return {"id": manifest["id"], "manifest_sha256": manifest_sha, "verified_at": timestamp(), "seconds": seconds}


def record_restore_check(args, state):
    previous = state.get("restore", {})
    if not previous.get("last_success_at") or previous.get("manifest_sha256") != args.expect_manifest:
        raise Failure("matching_completed_restore_required")
    cm = compose(args)
    if sql_info(cm)["revisions"] != [args.head]:
        raise Failure("restore_schema_verification_failed")
    capture(cm + ["exec", "-T", "backend", "python", "-m", "app.infra_health", "backend"],
            "restored_backend_not_ready")
    return {"id": previous["id"], "manifest_sha256": args.expect_manifest, "verified_at": timestamp()}


def check_release(args):
    cm = compose(args)
    if sql_info(cm)["revisions"] != [args.head]:
        raise Failure("release_schema_incompatible")
    if configured_images(cm, ("backend", "nginx")) != {"backend": args.backend_id, "nginx": args.web_id}:
        raise Failure("release_images_incompatible")
    return {"compatible": True, "alembic_head": args.head}


def rotate(args, state):
    previous = state.get("backup", {})
    sent = state.get("transfer", {})
    if previous.get("result") != "ok" or sent.get("result") != "ok" or sent.get("id") != previous.get("id"):
        raise Failure("rotation_requires_latest_external_copy")
    if sent.get("mount_verified") and args.mount_point is None:
        raise Failure("external_mount_required_for_rotation")
    check_mount(args.confirmed_bundle.resolve(), args.mount_point)
    with verified_bundle(args.confirmed_bundle, sent["manifest_sha256"]) as (verified, _, __):
        if (verified["id"] != sent["id"]
                or args.confirmed_bundle.resolve().parent == args.spool.resolve()
                or (utc_now() - datetime.fromisoformat(verified["started_at"])).total_seconds() > 26 * 3600):
            raise Failure("rotation_requires_latest_external_copy")
    daily, weekly = set(), set()
    retained = {sent["id"], state.get("restore", {}).get("id")}
    expired = []
    for bundle in sorted(args.spool.iterdir(), reverse=True):
        if not re.fullmatch(BUNDLE, bundle.name):
            continue
        manifest, _ = read_manifest(bundle)
        date = datetime.fromisoformat(manifest["started_at"]).date()
        week = date.isocalendar()[:2]
        if date not in daily and len(daily) < 7:
            daily.add(date)
            retained.add(bundle.name)
        if week not in weekly and len(weekly) < 4:
            weekly.add(week)
            retained.add(bundle.name)
        if bundle.name not in retained:
            expired.append(bundle)
    if args.apply:
        # Validate all candidates before unlinking the two known files.
        for bundle in expired:
            if {file.name for file in bundle.iterdir()} != {ARCHIVE, MANIFEST}:
                raise Failure("rotation_unexpected_files")
            if not (bundle / ARCHIVE).is_file() or (bundle / ARCHIVE).is_symlink():
                raise Failure("rotation_unexpected_files")
        for bundle in expired:
            (bundle / ARCHIVE).unlink()
            (bundle / MANIFEST).unlink()
            bundle.rmdir()
        fsync_dir(args.spool)
    return {"eligible": len(expired), "removed": len(expired) if args.apply else 0}


def stateful(args, operation):
    if args.home is None:
        raise Failure("operator_home_required")
    args.home.mkdir(mode=0o700, parents=True, exist_ok=True)
    args.spool = args.home / "backups"
    args.spool.mkdir(mode=0o700, exist_ok=True)
    state_path = args.home / "backup-status.json"
    with lock(args.home / "release.lock"):
        state = read_json(state_path) if state_path.exists() else {}
        entry = state.setdefault(args.operation.replace("-", "_"), {})
        entry.update(result="running", started_at=timestamp(), error=None)
        atomic_json(state_path, state)
        try:
            result = operation(args, state)
        except (Failure, OSError, sp.SubprocessError, KeyError, ValueError, TypeError) as error:
            entry.update(result="failed", finished_at=timestamp(), error=error_code(error))
            atomic_json(state_path, state)
            raise
        entry.update(result="ok", finished_at=timestamp(), last_success_at=timestamp())
        entry.update({key: value for key, value in result.items() if key in {"id", "manifest_sha256", "bytes", "mount_verified"}})
        atomic_json(state_path, state)
    return result


def error_code(error):
    if isinstance(error, Failure):
        return str(error)
    if isinstance(error, OSError):
        return "disk_low" if error.errno == 28 else "io_error"
    return "operation_failed"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path)
    parser.add_argument("-p", "--project", type=argument(PROJECT, "invalid Compose project name"))
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("-f", "--compose-file", type=Path, action="append", default=[])
    parser.add_argument("--reserve-mib", type=argument(r"\d{1,8}", "expected nonnegative MiB"), default="3072")
    commands = parser.add_subparsers(dest="operation", required=True)
    create = commands.add_parser("backup")
    create.add_argument("--git-sha", required=True, type=argument(r"[a-f0-9]{40}", "expected full Git SHA"))
    create.add_argument("--version", required=True, type=argument(r"\d+\.\d+\.\d+", "expected application version"))
    create.add_argument("--recipient", required=True, type=argument(r"age1[0-9a-z]{20,3000}", "expected age public recipient"))
    copy = commands.add_parser("transfer")
    copy.add_argument("bundle_id", type=argument(BUNDLE, "invalid backup ID"))
    copy.add_argument("destination", type=Path)
    copy.add_argument("--mount-point", type=Path)
    for name in ("verify", "restore"):
        command = commands.add_parser(name)
        command.add_argument("bundle", type=Path)
        required = name == "restore"
        command.add_argument("--expect-manifest", required=required, type=argument(SHA, "expected trusted manifest SHA-256"))
        command.add_argument("--identity", type=Path, required=required)
        if required:
            command.add_argument("--head", required=True, type=argument(HEAD, "invalid Alembic revision"))
            command.add_argument("--confirm-empty-project", required=True)
    checked = commands.add_parser("restore-check")
    checked.add_argument("--head", required=True, type=argument(HEAD, "invalid Alembic revision"))
    checked.add_argument("--expect-manifest", required=True, type=argument(SHA, "expected trusted manifest SHA-256"))
    checked.add_argument("--confirm-smoke", action="store_true", required=True)
    release = commands.add_parser("check-release")
    release.add_argument("--head", required=True, type=argument(HEAD, "invalid Alembic revision"))
    for name in ("backend-id", "web-id"):
        release.add_argument(f"--{name}", required=True, type=argument(IMAGE_ID, "expected immutable image ID"))
    prune = commands.add_parser("rotate")
    prune.add_argument("--confirmed-bundle", required=True, type=Path)
    prune.add_argument("--mount-point", type=Path)
    prune.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    args.reserve_mib = int(args.reserve_mib)
    os.umask(0o077)
    try:
        handler = {"verify": verify, "check-release": check_release}.get(args.operation)
        if handler:
            result = handler(args)
        else:
            actions = {"backup": backup, "transfer": transfer, "restore": restore, "rotate": rotate,
                       "restore-check": record_restore_check}
            result = stateful(args, actions[args.operation])
        print(json.dumps(result, indent=2, sort_keys=True))
    except (Failure, OSError, sp.SubprocessError, KeyError, ValueError, TypeError) as error:
        print(f"{args.operation}: {error_code(error)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
