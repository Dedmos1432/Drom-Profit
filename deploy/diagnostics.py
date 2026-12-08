#!/usr/bin/env python3
"""Read-only, bounded host-side collection for one deployment project."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import time


SERVICES = {"backend", "nginx", "postgres", "redis"}
LOG_WINDOW = "5m"
LOG_LINE_LIMIT = 10_000
REDIS_FIELDS = {
    "used_memory", "used_memory_rss", "maxmemory", "mem_not_counted_for_evict", "mem_fragmentation_ratio",
    "aof_enabled", "aof_current_size", "aof_base_size", "aof_rewrite_in_progress", "aof_last_cow_size",
    "aof_last_bgrewrite_status", "aof_last_write_status", "aof_last_rewrite_time_sec",
    "aof_delayed_fsync", "aof_pending_bio_fsync", "total_error_replies",
}
HTTP = re.compile(r"route=(api|asset|index|web) group=(session|import|api|static) status=(\d{3}) "
                  r"time=([0-9.]+) upstream_status=([0-9,-]+) upstream_time=([0-9.,-]+) limit=([A-Z_-]+)")
OUTCOME = re.compile(r"\b(listing_cache|listing_egress) outcome=([a-z0-9_]+)\b")
INSPECT = ('{{index .Config.Labels "com.docker.compose.service"}} {{.Id}} {{.State.Status}} '
           '{{.RestartCount}} {{.State.OOMKilled}} {{with index .State "Health"}}{{.Status}} '
           '{{.FailingStreak}}{{else}}none 0{{end}}')
POSTGRES_SQL = """
SELECT json_build_object(
  'connections', count(*) FILTER (WHERE backend_type = 'client backend'),
  'max_connections', current_setting('max_connections')::integer,
  'active', count(*) FILTER (WHERE state = 'active' AND backend_type = 'client backend'),
  'idle', count(*) FILTER (WHERE state = 'idle' AND backend_type = 'client backend'),
  'idle_in_transaction', count(*) FILTER (WHERE state LIKE 'idle in transaction%'),
  'transaction_max_ms', COALESCE(max(EXTRACT(EPOCH FROM (now() - xact_start)) * 1000), 0)::bigint,
  'autovacuum_running', count(*) FILTER (WHERE backend_type = 'autovacuum worker'),
  'autovacuum_max_ms', COALESCE(max(EXTRACT(EPOCH FROM (now() - query_start)) * 1000)
                                      FILTER (WHERE backend_type = 'autovacuum worker'), 0)::bigint,
  'database_bytes', pg_database_size(current_database()),
  'wal_disk_bytes', (SELECT COALESCE(sum(size), 0) FROM pg_ls_waldir()),
  'wal_generated_bytes', (SELECT wal_bytes FROM pg_stat_wal),
  'maintenance', (SELECT json_build_object('dead_tuples', COALESCE(sum(n_dead_tup), 0),
                             'autovacuums', COALESCE(sum(autovacuum_count), 0))
                  FROM pg_stat_user_tables WHERE schemaname = 'public'),
  'database_counters', (SELECT json_build_object('temp_files', temp_files, 'temp_bytes', temp_bytes,
                                                'rollbacks', xact_rollback, 'deadlocks', deadlocks)
                        FROM pg_stat_database WHERE datname = current_database())
)
FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid()
"""
PSQL = ('export PGPASSWORD=$(cat /run/secrets/postgres_observer) '
        'PGOPTIONS="-c statement_timeout=3000 -c default_transaction_read_only=on"; '
        'exec psql -X -h 127.0.0.1 -U drom_observer -d "$POSTGRES_DB" -At -v ON_ERROR_STOP=1')
REDIS = ('export REDISCLI_AUTH=$(cat /run/secrets/redis_observer); '
         'exec redis-cli -e --user drom_observer --raw "$@"')


def run(args, stdin=None):
    try:
        process = subprocess.run(args, input=stdin, encoding="utf-8", errors="replace", timeout=12,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return process.stdout if process.returncode == 0 else None


def number(raw):
    if re.fullmatch(r"-?\d+", raw):
        return int(raw)
    if re.fullmatch(r"-?[0-9]+\.[0-9]+", raw):
        return float(raw)
    return None


def bytes_used(value):
    match = re.fullmatch(r"([0-9.]+)\s*(B|KiB|MiB|GiB|kB|MB|GB)", value.strip())
    if not match:
        return None
    factors = {"B": 1, "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3, "kB": 1000, "MB": 10**6, "GB": 10**9}
    return round(float(match[1]) * factors[match[2]])


def percentile(values, ratio):
    return round(sorted(values)[math.ceil(len(values) * ratio) - 1], 3) if values else None


def counters():
    if not Path("/proc/stat").exists():
        return {}
    try:
        cpu = [int(x) for x in Path("/proc/stat").read_text().splitlines()[0].split()[1:9]]
        vm = dict(line.split() for line in Path("/proc/vmstat").read_text().splitlines())
        return {"timestamp": time.time(), "ticks": sum(cpu), "idle": cpu[3], "io_wait": cpu[4],
                "swap_in": int(vm["pswpin"]), "swap_out": int(vm["pswpout"]), "oom": int(vm.get("oom_kill", "0"))}
    except (OSError, ValueError, IndexError, KeyError):
        return {}


def host_metrics(old, current, docker_root):
    result = {}
    if Path("/proc/meminfo").is_file():
        try:
            memory = {line.split(":")[0]: int(line.split()[1]) * 1024
                      for line in Path("/proc/meminfo").read_text().splitlines()}
            result.update(mem_available_bytes=memory["MemAvailable"],
                          swap_used_bytes=memory["SwapTotal"] - memory["SwapFree"],
                          load_average=list(os.getloadavg()))
        except (OSError, KeyError, ValueError):
            pass
    if old and current and current["ticks"] > old["ticks"]:
        total = current["ticks"] - old["ticks"]
        idle = current["idle"] - old["idle"]
        wait = current["io_wait"] - old["io_wait"]
        result.update(cpu_percent=round(100 * (total - idle - wait) / total, 2),
                      io_wait_percent=round(100 * wait / total, 2),
                      interval_seconds=round(current["timestamp"] - old["timestamp"], 1))
        for key in ("swap_in", "swap_out", "oom"):
            if current[key] >= old[key]:
                result[key + "_delta"] = current[key] - old[key]
    disks = {"host": Path("/")}
    if docker_root:
        disks["docker"] = Path(docker_root)
    for name, location in disks.items():
        try:
            usage = shutil.disk_usage(location)
            result[name + "_disk_free_bytes"] = usage.free
            result[name + "_disk_free_percent"] = round(100 * usage.free / usage.total, 2)
        except OSError:
            pass
    return result


def container_metrics(compose, docker_root):
    ids = (run(compose + ["ps", "-aq"]) or "").split()
    if not ids:
        return {}
    result = {}
    for line in (run(["docker", "inspect", "--format", INSPECT, *ids]) or "").splitlines():
        fields = line.split()
        if len(fields) != 7:
            continue
        service, ident, status, restarts, oom, health, streak = fields
        if service not in SERVICES:
            continue
        result[service] = {"id": ident, "status": status, "restarts": int(restarts), "oom_killed": oom == "true",
                           "health": health, "failing_streak": int(streak), "log_bytes": None}
        if docker_root and re.fullmatch(r"[a-f0-9]{64}", ident):
            try:
                logs = Path(docker_root) / "containers" / ident / "local-logs"
                result[service]["log_bytes"] = sum(f.stat().st_size for f in logs.iterdir() if f.is_file())
            except OSError:
                pass
    running = {v["id"]: k for k, v in result.items() if v["status"] == "running"}
    if running:
        output = run(["docker", "stats", "--no-stream", "--no-trunc", "--format", "{{json .}}", *running]) or ""
        for line in output.splitlines():
            item = json.loads(line)
            service = running.get(item["ID"])
            if service:
                usage, limit = item["MemUsage"].split(" / ")
                result[service].update(memory_bytes=bytes_used(usage), memory_limit_bytes=bytes_used(limit),
                                       cpu_percent=number(item["CPUPerc"].rstrip("%")))
    for service, directory in (("postgres", "/var/lib/postgresql/data"), ("redis", "/data")):
        if result.get(service, {}).get("status") == "running":
            output = run(compose + ["exec", "-T", service, "du", "-sk", directory])
            result[service]["volume_bytes"] = int(output.split()[0]) * 1024 if output else None
    for metrics in result.values():
        metrics.pop("id")
    return result


def postgres_metrics(compose):
    output = run(compose + ["exec", "-T", "postgres", "sh", "-ec", PSQL], POSTGRES_SQL + ";\n")
    if not output:
        return {"available": False}
    return {"available": True, **json.loads(output)}


def redis_metrics(compose, scope, generation, policy):
    def redis(*tokens):
        return run(compose + ["exec", "-T", "redis", "sh", "-ec", REDIS, "redis-observer", *tokens])

    info = redis("INFO", "memory", "persistence", "stats", "errorstats", "latencystats")
    result = {"available": bool(info), "authority": "disabled" if scope is None else "unavailable"}
    if not info:
        return result
    for line in info.splitlines():
        key, _, raw = line.partition(":")
        if key in REDIS_FIELDS:
            result[key] = raw if raw in ("ok", "err") else number(raw)
        elif key == "errorstat_OOM":
            result["oom_errors"] = number(raw.removeprefix("count="))
        elif key in ("latency_percentiles_usec_eval", "latency_percentiles_usec_set", "latency_percentiles_usec_get"):
            result[key] = {q: number(n) for q, n in re.findall(r"(p\d+)=(\d+(?:\.\d+)?)", raw)}
    result.setdefault("oom_errors", 0)
    if scope is None:
        return result
    prefix = f"drom:egress:{scope}:"
    raw = redis("GET", prefix + "state")
    ttl = redis("PTTL", prefix + "state")
    clock = redis("TIME")
    if not raw or not clock or ttl is None or ttl.strip() != "-1":
        return result
    try:
        state = json.loads(raw)
        seconds, micros = map(int, clock.split())
        now = seconds * 1000 + micros // 1000
        if not isinstance(state, dict) or state.get("generation") != generation or state.get("policy") != policy:
            return result
        cooldown = state.get("cooldown_until")
        boundary = state.get("next_start")
        if not all(type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in (cooldown, boundary)):
            return result
        pending = state.get("pending")
        match state.get("status"):
            case "paused":
                result["authority"] = "paused"
            case "pending" if isinstance(pending, dict):
                slot = redis("GET", prefix + "slot")
                result["authority"] = "pending" if slot and slot.strip() == pending.get("id") else "paused"
            case "ready" if not isinstance(pending, dict):
                result["authority"] = "cooldown" if cooldown > now else "ready"
    except (ValueError, OverflowError):
        pass
    return result


def log_metrics(compose):
    def logs(name):
        return run(compose + ["logs", "--since", LOG_WINDOW, "--tail", str(LOG_LINE_LIMIT),
                              "--no-color", "--no-log-prefix", name])

    nginx, backend, postgres = (logs(name) for name in ("nginx", "backend", "postgres"))
    counts, latencies, statuses = Counter(), defaultdict(list), Counter()
    edge_429 = source_429 = import_success = consecutive = max_consecutive = 0
    for match in HTTP.finditer(nginx or ""):
        _, group, code, duration, upstream, _, limit = match.groups()
        status = int(code)
        counts[group] += 1
        statuses[code] += 1
        latencies[group].append(float(duration) * 1000)
        edge_429 += status == 429 and limit == "REJECTED"
        source_429 += group == "import" and status == 429 and upstream == "429"
        import_success += group == "import" and upstream == "201"
        consecutive = consecutive + 1 if status >= 500 else 0
        max_consecutive = max(max_consecutive, consecutive)
    outcomes = Counter(f"{kind}.{outcome}" for kind, outcome in OUTCOME.findall(backend or "")
                       if outcome in {"hit", "miss", "invalid_miss", "redis_fault", "configuration_fault",
                                      "write", "429", "503", "wait"})
    maintenance = [float(s) for s in re.findall(r"elapsed: (\d+(?:\.\d+)?) s", postgres or "")]
    return {"window": LOG_WINDOW, "line_limit_per_service": LOG_LINE_LIMIT,
            "sources_available": {"nginx": nginx is not None, "backend": backend is not None,
            "postgres": postgres is not None}, "requests": dict(counts), "statuses": dict(statuses),
            "p95_ms": {k: percentile(v, .95) for k, v in latencies.items()},
            "errors_5xx": sum(n for code, n in statuses.items() if code.startswith("5")),
            "http_5xx_streak": max_consecutive, "edge_429": edge_429, "source_429": source_429,
            "import_201": import_success, "listing_outcomes": dict(outcomes),
            "pool_timeouts": (backend or "").count("db_pool_timeout"),
            "postgres_logged_errors": sum("ERROR:" in line or "FATAL:" in line for line in (postgres or "").splitlines()),
            "postgres_maintenance_max_seconds": max(maintenance, default=None)}


def assess(report, previous, current):
    host, redis, postgres, services, logs = (report[key] for key in ("host", "redis", "postgres", "containers", "logs"))
    alerts = []

    def signal(condition, name):
        if condition:
            alerts.append(name)

    time_span = max(0, min(300, host.get("interval_seconds", 0)))
    busy = previous.get("busy_seconds", 0) + time_span if host.get("cpu_percent", 0) > 85 else 0
    swapping = host.get("swap_in_delta", 0) + host.get("swap_out_delta", 0) > 0
    swap_seconds = previous.get("swap_seconds", 0) + time_span if swapping else 0
    signal(busy >= 300, "host_cpu_over_85")
    signal(host.get("mem_available_bytes", 128 * 1024**2) < 128 * 1024**2, "host_memory_below_128_mib")
    signal(swap_seconds >= 120, "host_sustained_swap")
    disk = min((value for key, value in host.items() if key.endswith("disk_free_percent")), default=100)
    signal(disk < 15, "disk_below_15_percent")
    signal(15 <= disk < 25, "disk_below_25_percent")
    if redis.get("maxmemory") and redis.get("used_memory") is not None:
        counted = max(0, redis["used_memory"] - (redis.get("mem_not_counted_for_evict") or 0))
        ratio = counted / redis["maxmemory"]
        redis["maxmemory_percent"] = round(ratio * 100, 2)
        signal(ratio >= .9, "redis_memory_at_90_percent")
        signal(.75 <= ratio < .9, "redis_memory_at_75_percent")
    oom_errors = redis.get("oom_errors", 0) or 0
    previous_errors = previous.get("redis_oom_errors", 0)
    signal(oom_errors > previous_errors or (0 < oom_errors < previous_errors)
           or redis.get("aof_last_write_status") == "err", "redis_write_error")
    signal(redis.get("aof_last_bgrewrite_status") == "err", "redis_rewrite_error")
    signal(redis.get("authority") in ("paused", "unavailable"), "redis_authority_unavailable")
    signal(host.get("oom_delta", 0) or report.get("container_oom_events")
           or any(s["oom_killed"] for s in services.values()), "oom_event")
    if postgres.get("max_connections"):
        signal(postgres["connections"] / postgres["max_connections"] > .8, "postgres_connections_over_80_percent")
    total = sum(logs["statuses"].values())
    signal((total >= 100 and logs["errors_5xx"] / total >= .01) or
           logs["http_5xx_streak"] >= 3, "http_5xx")
    signal(logs["pool_timeouts"], "postgres_pool_timeout")
    for name in sorted(SERVICES):
        svc = services.get(name)
        signal(svc is None or svc["status"] != "running", f"{name}_not_running")
        signal(svc and svc["failing_streak"] >= 3, f"{name}_health_failed")
    signal(not postgres["available"], "postgres_observer_unavailable")
    signal(not redis["available"], "redis_observer_unavailable")
    state = {"counters": current, "busy_seconds": busy, "swap_seconds": swap_seconds, "redis_oom_errors": oom_errors}
    return alerts, state


def persist(directory, state, report):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    state_path = directory / "state.json"
    old = directory / "history.1.jsonl"
    history = directory / "history.jsonl"
    line = json.dumps(report, ensure_ascii=True) + "\n"
    if history.exists() and history.stat().st_size + len(line) > 1024**2:
        history.replace(old)
    with history.open("a", encoding="utf-8") as file:
        file.write(line)
    temporary = directory / "state.tmp"
    temporary.write_text(json.dumps(state), encoding="utf-8")
    temporary.replace(state_path)


def backup_status(path, restore_path):
    def load(file):
        try:
            with file.open("rb") as stream:
                raw = stream.read(65537)
            state = json.loads(raw) if len(raw) <= 65536 else {}
            return state if isinstance(state, dict) else {}
        except (OSError, ValueError):
            return {}

    def time_field(entry, key):
        value = entry.get(key)
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T[0-9:]{8}\+00:00", value):
            return None
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None

    state = load(path) if path else {}
    restored = load(restore_path) if restore_path else state
    now = datetime.now(timezone.utc)
    result, signals = {}, []
    for name in ("backup", "transfer", "restore_check"):
        entry = (restored if name == "restore_check" else state).get(name, {})
        if not isinstance(entry, dict):
            entry = {}
        status = entry.get("result")
        last = time_field(entry, "last_success_at")
        started = time_field(entry, "started_at")
        elapsed = (now - last).total_seconds() if last else None
        result[name] = {
            "result": status if status in ("running", "ok", "failed") else "unknown",
            "last_success_at": last.isoformat() if last else None,
            "age_seconds": round(elapsed) if elapsed is not None and elapsed >= 0 else None,
        }
        if name == "transfer":
            result[name]["mount_verified"] = entry.get("mount_verified") is True
            if last is not None and not result[name]["mount_verified"]:
                signals.append("transfer_mount_unverified")
        if status == "failed":
            signals.append(f"{name}_failed")
        if status == "running" and (started is None or (now - started).total_seconds() >= 3600):
            signals.append(f"{name}_possibly_partial")
        if entry.get("error") == "disk_low":
            signals.append(f"{name}_disk_low")
        if name != "restore_check" and (elapsed is None or not 0 <= elapsed <= 26 * 3600):
            signals.append(f"{name}_stale_or_missing")
        if name == "restore_check" and last is None:
            signals.append("restore_check_missing")
    try:
        result["partial_bundles"] = sum(bundle.is_dir() for bundle in (path.parent / "backups").glob(".partial-*")) if path else 0
    except OSError:
        result["partial_bundles"] = None
    if result["partial_bundles"] and result["backup"]["result"] != "running":
        signals.append("backup_unpublished_bundles")
    return result, signals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-p", "--project", required=True)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("-f", "--compose-file", type=Path, action="append", default=[])
    parser.add_argument("--state-dir", type=Path)
    parser.add_argument("--backup-state", type=Path)
    parser.add_argument("--restore-state", type=Path)
    parser.add_argument("--egress-scope")
    parser.add_argument("--egress-generation")
    parser.add_argument("--egress-policy")
    args = parser.parse_args()
    egress = (args.egress_scope, args.egress_generation, args.egress_policy)
    if any(egress) and not (all(egress) and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", args.egress_scope)
                            and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", args.egress_generation)
                            and re.fullmatch(r"[0-9]+(?::[0-9]+)+", args.egress_policy)):
        parser.error("egress scope, generation and numeric policy signature must be supplied together")
    previous = {}
    if args.state_dir:
        os.umask(0o077)
        try:
            loaded = json.loads((args.state_dir / "state.json").read_text(encoding="utf-8"))
            previous = loaded if isinstance(loaded, dict) else {}
        except (OSError, ValueError):
            pass
    starting = previous.get("counters") or counters()
    compose = ["docker", "compose", "-p", args.project, "--env-file", str(args.env_file)]
    for file in args.compose_file or [Path(__file__).with_name("compose.yaml")]:
        compose.extend(("-f", str(file)))
    docker_root = (run(["docker", "info", "--format", "{{.DockerRootDir}}"]) or "").strip() if os.name == "posix" else ""
    end = int(time.time())
    oom = run(["docker", "events", "--since", str(end-300), "--until", str(end), "--filter", "type=container",
               "--filter", "event=oom", "--filter", f"label=com.docker.compose.project={args.project}"])
    report = {"timestamp": datetime.now(timezone.utc).isoformat(),
              "containers": container_metrics(compose, docker_root),
              "container_oom_events": len(oom.splitlines()) if oom is not None else None,
              "postgres": postgres_metrics(compose), "redis": redis_metrics(compose, *egress),
              "logs": log_metrics(compose)}
    current = counters()
    report["host"] = host_metrics(starting, current, docker_root)
    report["signals"], state = assess(report, previous, current)
    if args.backup_state:
        report["backups"], signals = backup_status(args.backup_state, args.restore_state)
        report["signals"].extend(signals)
    if args.state_dir:
        persist(args.state_dir, state, report)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
